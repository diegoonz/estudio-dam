# Estudio DAM (escritorio)

App de Windows que sustituye a Agenda DAM. Estudio DAM v3 es local y sin IA: esta app arranca el servidor de `..\app`, pone la ventana, los avisos y el aviso al apagar. Ya no hay VPS ni contraseña.

- **Ventana**: abre `http://127.0.0.1:8790/` en Edge en modo app, con su icono.
- **Servidor local**: al arrancar, si `api/salud` no responde, lanza `py -3 -m estudio.servidor` (con `pyw`/`pythonw` si existen, sin consola) desde `..\app` con `PUERTO=8790`, y lo para al salir. Si ya estaba en marcha (por ejemplo con `arrancar_dev.cmd`) lo reutiliza y no lo toca. El log va a `datos\servidor.log` (se trunca pasado 1 MB). Si no arranca, avisa con una notificación y los avisos siguen con el último panel guardado. El `.exe` no lleva el servidor: usa el Python del PC, así que cambiar el servidor no obliga a recompilar.
- **Avisos**: cada 5 minutos lee el panel y lanza una notificación de Windows 24 h y 2 h antes de cada entrega, examen o evento sin hacer. No repite avisos y, si el PC estaba apagado, avisa al encender de lo que aún no ha vencido.
- **Aviso al apagar**: desde las 14:05, al apagar o reiniciar pregunta «¿Tienes tareas que apuntar?». Cancelar abre una ventanita para apuntar (título, módulo, tipo, fecha opcional y notas) y luego ofrece apagar.
- **Sin conexión**: lo que apuntes se guarda y se envía cuando vuelva el servidor; los avisos siguen con el último panel guardado.

## Instalar

1. Doble clic en `instalar.cmd`.
2. No pide usuario ni contraseña (el servidor es local). Ajustes en `config.json`, bloque `servidor` (`arrancar`, `carpeta_app`, `python` vacío = automático, `puerto`, `espera_segundos`). Con una URL no local (o `--url` para pruebas) vuelve el acceso con usuario y contraseña (`datos\acceso.bin`).

Quitar: `desinstalar.cmd` (deja `datos\`).

## Uso desde la línea de comandos

| Orden | Qué hace |
| --- | --- |
| `pythonw estudio_escritorio.pyw` | Arranca y abre la ventana |
| `... --abrir` | Solo abre la ventana |
| `... --apuntar` | Ventanita para apuntar una tarea |
| `py -3 estudio_escritorio.pyw --consola` | Muestra el log por pantalla |
| `... --consola --silencio` | Pruebas: sin notificaciones, ventana ni aviso de apagado |

## Pruebas

```
cd C:\EstudioDAM\escritorio
py -3 -m unittest discover -s tests
```

Solo usa la librería estándar de Python (tkinter incluido).

## Icono e identidad de Windows

El diseño fuente es `herramientas/icono_estudio.png`. Ejecuta `python herramientas/crear_icono.py` desde la raíz para convertirlo al ICO de Windows (16–256 px), al favicon y a los PNG de la web. Requiere Pillow para esa conversión.

`compilar.ps1 -Python RUTA_A_PYTHON` reconstruye `EstudioDAM.exe` con PyInstaller. No incluye `datos/` ni las credenciales. Si Windows mantiene el ejecutable abierto, cierra Estudio DAM antes de sustituirlo. Después ejecuta `instalar.cmd` para actualizar los accesos y su AppUserModelID.

El acceso directo, las notificaciones y las ventanas usan `Diego.EstudioDAM`. Se reconocen también los títulos de cada página (por ejemplo, `Buscar · Estudio DAM`) y se comprueba que pertenezcan a Edge o Chrome antes de asignarles la identidad. El icono de ventana se vuelve a aplicar mientras carga la página.

Los accesos anclados anteriores pueden conservar su identidad antigua: desánclalos y vuelve a anclar el acceso actualizado **Estudio DAM** del menú Inicio. Comprueba después que abrirlo y cambiar de pestaña mantiene un solo grupo en la barra de tareas.
