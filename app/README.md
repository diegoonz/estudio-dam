# Estudio DAM v3 (local y sin IA)

Servidor local (Python con la librería estándar y SQLite FTS5) y web sin librerías externas. Pestañas: **Hoy**, **Calendario**, **Notas**, **Buscar** y **Retos**. No hace ninguna llamada de red saliente: ni IA, ni n8n, ni Sallenet, ni git pull, ni CDNs.

## Arrancar
- Para probar: en esta carpeta, `py -3 -m estudio.servidor`. Web en http://127.0.0.1:8790/.
- De diario: `EstudioDAM.exe` (`..\escritorio\`) arranca este mismo servidor en segundo plano y abre la ventana.
- Solo puede haber un servidor por puerto (uso exclusivo del puerto): es lo que garantiza un único escritor de los datos.

## Datos y ajustes
Todo va en `datos\` (fuera de git): `estudio.db` (Calendario, notas, índice del buscador), `carteles\`, `retos\` (progreso propio de Retos) y, opcional, `ajustes.json`:
```json
{"carpeta_apuntes": "D:\\ModulosDAM", "carpeta_retos": "D:\\ModulosDAM\\RetosProgramacion", "puerto": 8790}
```
Las variables de entorno mandan sobre `ajustes.json`:

| Variable | Clave de ajustes.json | Por defecto | Para qué |
|---|---|---|---|
| `DATOS` | | `app\datos` | Carpeta de datos |
| `HOST` / `PUERTO` | `host` / `puerto` | `127.0.0.1` / `8790` | Dónde escucha |
| `MODULOS_DIR` (o `REPO_LOCAL`) | `carpeta_apuntes` | `D:\ModulosDAM` | Apuntes que indexa el buscador (no se modifican ni se actualizan con git) |
| `RETOS_DIR` | `carpeta_retos` | `<apuntes>\RetosProgramacion` | Contenido de Reto Diario (solo lectura) |
| `RETOS_DATOS` | | `datos\retos` | Progreso de Retos de Estudio DAM |
| `INTERVALO_MIN` | `intervalo_min` | `60` | Minutos entre reindexados |
| `NIVEL_LOG`, `UMBRAL_SALUD_MIN`, `UMBRAL_LENTO_MS` | | `info`, `150`, `1000` | Registro y salud |

## Retos
`estudio\retodiario\` es una copia del núcleo de Reto Diario (`RetosProgramacion\nucleo\`, de Diego) con atribución en cada archivo y los cambios marcados con «v3»: sin profe con IA y sin git. `estudio\motor.py` lo sirve en `api/motor/*` con las mismas rutas y respuestas que la API de Reto Diario (`/api/resumen` → `api/motor/resumen`). Corrige en local con `javac` y `java`; si no hay JDK, `api/motor/ping` y `api/salud` lo dicen con un mensaje claro.

**Un solo escritor:** del contenido de Reto Diario solo se leen `cursos\`, `recuperaciones\`, `conocimiento\` y `java\`. El progreso de Estudio DAM está en `datos\retos\` (mismo formato que Reto Diario). La primera vez se copia el de `RetosProgramacion\datos\` (queda anotado en `datos\retos\importado.json`); a partir de ahí cada app lleva el suyo. Para volver a copiarlo: cierra la app, borra `datos\retos\estado.json` y vuelve a abrir.

## Pruebas
```
py -3 -m unittest discover -s tests
```
Usan carpetas temporales (nunca `datos\`). La prueba de Java real se omite si no hay JDK.

## Migrar los datos de la v2 (VPS)
`py -3 ..\herramientas\migrar_datos_v3.py --origen <estudio.db de la v2>` (con la app cerrada; `--simular` para ver qué haría). Copia el Calendario y las notas (también las de los cuadernos, como notas con la etiqueta «cuaderno»). No toca el origen y hace copia previa del destino.

## Observabilidad
- **Registro** (`estudio/registro.py`): una línea JSON por evento a stdout, con `ts`, `nivel`, `evento`, `id` y `entrada` (`arranque`, `programado`, `boton` o `escritorio`). Nunca se escriben cuerpos de petición, la query de las URLs ni el texto de las búsquedas (solo `q_len`).
- **Peticiones**: `X-Request-Id` aceptado o generado y devuelto siempre. Evento `http` con `metodo`, `ruta`, `estado` y `ms`.
- **Métricas** (`GET api/metricas`): por método, ruta plantilla y clase de estado, cuenta y p50/p95/p99 de las últimas 500.
- **Salud** (`GET api/salud`): `{estado, comprobaciones:{bd, apuntes, indexado, retos}}`. `apuntes` degrada si no existe la carpeta; `indexado` si pasan más de `UMBRAL_SALUD_MIN` minutos sin indexar bien; `retos` solo avisa (JDK que falta). 200 en `ok` y `degradado`, 503 si la BD no abre.

## API
- Buscador: `GET api/buscar?q=&modulo=&limite=20` · `GET api/estado` · `POST api/actualizar` (reindexa) · `GET api/biblioteca?modulo=&origen=repo&ruta=` · `GET api/biblioteca/archivo`.
- Calendario: `GET api/panel?dias=60` · `GET api/calendario?inicio=&fin=` · `GET api/tareas` · `POST api/tareas/hecho {clave, hecho}` · `POST api/manual` (`titulo`, `modulo`, `tipo`: entrega, examen, evento, tarea, apunte o ejercicio; `fecha` opcional `AAAA-MM-DDTHH:MM`, `notas`, `importante`) · `POST api/manual/<id>` · `POST api/manual/<id>/borrar` · `POST api/manual/interpretar {texto}` · `POST api/manual/lote {entradas}` · carteles en `api/carteles`.
- Módulos (`estudio/rutas.py`): `api/hoy`, `api/bloc` (notas con `etiquetas`; `GET api/bloc/etiquetas`), `api/retos`, `api/recup`, `api/motor`.
- Todos los POST rechazan (403) un `Origin` distinto de `Host` o `Sec-Fetch-Site: cross-site`.

