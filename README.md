# kindle-cover-fix

Script para subir libros AZW3 al **Kindle Colorsoft** (y otros Kindle modernos) con las carátulas de Calibre visibles.

## El problema

Amazon bloquea las carátulas de libros sideloaded (cargados por USB) en los Kindle modernos. El firmware ignora la portada incrustada si el libro está marcado como `EBOK` (libro de tienda).

## La solución

Este script parcha el registro binario **EXTH 501 (cdetype)** dentro del AZW3, cambiándolo de `EBOK` a `PDOC` (Documento Personal). Esto fuerza al Kindle a extraer y mostrar la portada incrustada.

### Flujo por cada AZW3:
1. Busca la portada en tu biblioteca de Calibre (match por título)
2. Incrusta la portada con `ebook-meta`
3. Parcha `EXTH 501` de `EBOK` → `PDOC`
4. Sube al Kindle vía `gio copy` (MTP)

## Requisitos

- **Calibre** instalado (`ebook-meta` en PATH)
- **Python 3** con `difflib` y `sqlite3` (stdlib)
- **gio** (GVFS, incluido en la mayoría de distros Linux con GNOME)
- Kindle conectado por USB

## Uso

1. Coloca tus archivos `.azw3` en la carpeta `ebook-upload/`

2. **Cierra Calibre** (bloquea la conexión MTP del Kindle)

3. Ejecuta:

```bash
# Ver qué haría sin modificar nada
python3 fix_kindle_covers.py --dry-run

# Ejecutar
python3 fix_kindle_covers.py
```

4. **Reinicia el Kindle** para que re-indexe los libros y muestre las carátulas.

## Configuración

Edita las constantes al inicio de `fix_kindle_covers.py`:

```python
UPLOAD_DIR    = ...  # Carpeta con los AZW3 a subir
CALIBRE_ROOT  = ...  # Raíz de tu biblioteca Calibre
KINDLE_MTP_ID = ...  # ID MTP de tu Kindle (ver `gio mount -li`)
```

## Notas

- No modifica los archivos originales en `ebook-upload/` (trabaja sobre copias en `/tmp`)
- Compatible con Kindle Colorsoft, Paperwhite 11ª gen+, Scribe
- Si el Kindle borra las carátulas al conectarse a WiFi, ponlo en **Modo Avión**
