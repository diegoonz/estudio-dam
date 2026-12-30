# Estudio DAM

**EN** · My local study hub for a two-year software development degree: calendar, notes, full-text search over class material and Java challenges that compile and grade themselves. Python standard library, SQLite FTS5 and plain JavaScript. It makes no outgoing network calls.

**ES** · Mi centro de estudio local para 2.º de DAM: calendario, notas, buscador de apuntes y retos de Java que se compilan y corrigen solos. Python con la librería estándar, SQLite FTS5 y JavaScript sin librerías. No hace llamadas a internet.

| Carpeta | Contenido |
|---|---|
| `app/` | Servidor y web, con 168 pruebas |
| `escritorio/` | Programa de Windows que arranca el servidor y avisa de entregas, con 69 pruebas |
| `herramientas/` | Migración de datos desde la versión anterior |

## Arrancar
```
cd app
pip install -r requirements.txt
python -m estudio.servidor        # http://127.0.0.1:8790
python -m unittest discover -s tests
```
Los retos necesitan un JDK. Las pruebas de `escritorio/` están pensadas para Windows.

Los apuntes, los retos del profesorado y mis datos no están en el repo. Más detalles en [`app/README.md`](app/README.md). Desarrollado con ayuda de IA (Claude Code).
