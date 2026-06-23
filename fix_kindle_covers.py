#!/usr/bin/env python3
"""
fix_kindle_covers.py — Sube AZW3 desde ebook-upload/ al Kindle Colorsoft
con portada incrustada y cdetype parcheado a PDOC.

Flujo por cada AZW3 en ebook-upload/:
  1. Busca la portada en Calibre (match por título)
  2. Incrusta la portada con ebook-meta
  3. Parcha EXTH 501 (cdetype) de EBOK a PDOC (o lo inyecta si no existe)
  4. Sube al Kindle vía gio copy (MTP)

Uso:
  python3 fix_kindle_covers.py
  python3 fix_kindle_covers.py --dry-run
"""
import argparse
import os
import sqlite3
import struct
import subprocess
import shutil
import sys
from difflib import SequenceMatcher

# ── Configuración fija ──────────────────────────────────────────────
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(SCRIPT_DIR, 'ebook-upload')
CALIBRE_ROOT = '/media/outrera/802fa199-ed78-48b7-9449-b5d1e2c66f87/Amazon-Kindler'
KINDLE_MTP_ID = 'Amazon_Kindle_Colorsoft_Signature_Edition_GN44560145230101'
KINDLE_MTP_DOCS = f'mtp://{KINDLE_MTP_ID}/Internal Storage/documents'
# ────────────────────────────────────────────────────────────────────


def norm(s: str) -> str:
    return "".join(c for c in s.lower() if c.isalnum() or c.isspace()).strip()


def read_calibre_db():
    """Lee Calibre y devuelve libros con portada."""
    db = os.path.join(CALIBRE_ROOT, 'metadata.db')
    if not os.path.exists(db):
        raise FileNotFoundError(f"No se encontró metadata.db en {CALIBRE_ROOT}")
    conn = sqlite3.connect(db)
    cur = conn.cursor()
    cur.execute('SELECT id, title, path FROM books')
    books = []
    for id_, title, path in cur.fetchall():
        folder = os.path.join(CALIBRE_ROOT, path)
        cover = None
        for name in ('cover.jpg', 'cover.jpeg', 'cover.png'):
            p = os.path.join(folder, name)
            if os.path.exists(p):
                cover = p
                break
        if not cover and os.path.exists(folder):
            for f in os.listdir(folder):
                if f.lower().endswith(('.jpg', '.jpeg', '.png')):
                    cover = os.path.join(folder, f)
                    break
        if cover:
            books.append({'id': id_, 'title': title, 'cover': cover, 'norm': norm(title)})
    conn.close()
    return books


def best_match(name, books):
    best = None
    best_score = 0.0
    for b in books:
        score = SequenceMatcher(None, name, b['norm']).ratio()
        if score > best_score:
            best_score = score
            best = b
    return best, best_score


def patch_cdetype(filepath):
    """
    Parcha EXTH 501 (cdetype) a PDOC en un AZW3.
    Si no existe el registro 501, sobreescribe el registro 528 (menos importante).
    Si 528 tampoco existe, inyecta 501 al final de los registros EXTH.
    Retorna True si se parcheó correctamente.
    """
    with open(filepath, 'rb') as f:
        data = bytearray(f.read())

    exth_offset = data.find(b'EXTH')
    if exth_offset == -1:
        print('    WARN: Sin cabecera EXTH, no se puede parchar')
        return False

    record_count = struct.unpack_from('>I', data, exth_offset + 8)[0]
    pos = exth_offset + 12

    found_501 = False
    rec_528_pos = None
    end_pos = pos  # para rastrear el final de los registros

    for _ in range(record_count):
        rec_type = struct.unpack_from('>I', data, pos)[0]
        rec_len = struct.unpack_from('>I', data, pos + 4)[0]

        if rec_type == 501:
            rec_data = data[pos + 8:pos + rec_len]
            current = rec_data.decode('ascii', errors='replace').strip('\x00')
            if current == 'PDOC':
                print(f'    EXTH 501 ya es PDOC ✓')
                return True
            # Parchar in-place (EBOK y PDOC son 4 bytes)
            data_len = rec_len - 8
            data[pos + 8:pos + rec_len] = b'PDOC' + b'\x00' * (data_len - 4)
            found_501 = True
            print(f'    EXTH 501: "{current}" → "PDOC" ✓')
            break

        if rec_type == 528 and rec_len == 12:
            rec_528_pos = pos

        pos += rec_len
        end_pos = pos

    if not found_501 and rec_528_pos is not None:
        # Sobreescribir 528 (4 bytes "true") con 501 (4 bytes "PDOC") — mismo tamaño
        struct.pack_into('>I', data, rec_528_pos, 501)
        data[rec_528_pos + 8:rec_528_pos + 12] = b'PDOC'
        found_501 = True
        print('    EXTH 528→501: sobreescrito con "PDOC" ✓')

    if not found_501:
        # Inyectar registro 501 al final de los registros EXTH
        old_header_len = struct.unpack_from('>I', data, exth_offset + 4)[0]
        new_rec = struct.pack('>I', 501) + struct.pack('>I', 12) + b'PDOC'
        data[end_pos:end_pos] = new_rec
        struct.pack_into('>I', data, exth_offset + 8, record_count + 1)
        struct.pack_into('>I', data, exth_offset + 4, old_header_len + 12)
        found_501 = True
        print('    EXTH 501 inyectado como "PDOC" ✓')

    with open(filepath, 'wb') as f:
        f.write(data)

    return found_501


def ensure_kindle_mounted():
    """Monta el Kindle vía MTP y verifica acceso."""
    res = subprocess.run(
        ['gio', 'mount', f'mtp://{KINDLE_MTP_ID}/'],
        capture_output=True, text=True
    )
    # Verificar que podemos listar
    res = subprocess.run(
        ['gio', 'list', KINDLE_MTP_DOCS],
        capture_output=True, text=True
    )
    if res.returncode != 0:
        print(f'ERROR: No se puede acceder al Kindle.\n{res.stderr}')
        print('Asegúrate de que:')
        print('  1. El Kindle está conectado por USB')
        print('  2. Calibre está CERRADO')
        sys.exit(1)
    return True


def main():
    p = argparse.ArgumentParser(description='Sube AZW3 al Kindle Colorsoft con portada y cdetype=PDOC')
    p.add_argument('--dry-run', action='store_true', help='Solo mostrar qué haría sin modificar nada')
    p.add_argument('--min-score', type=float, default=0.50, help='Umbral de coincidencia (0-1)')
    args = p.parse_args()

    # 1. Verificar carpeta de subida
    if not os.path.isdir(UPLOAD_DIR):
        os.makedirs(UPLOAD_DIR)
        print(f'Carpeta creada: {UPLOAD_DIR}')
        print('Coloca tus AZW3 ahí y vuelve a ejecutar.')
        sys.exit(0)

    azw3_files = sorted([f for f in os.listdir(UPLOAD_DIR) if f.lower().endswith('.azw3')])
    if not azw3_files:
        print(f'No hay archivos AZW3 en {UPLOAD_DIR}')
        sys.exit(0)

    print(f'Encontrados {len(azw3_files)} AZW3 en ebook-upload/\n')

    # 2. Leer Calibre
    books = read_calibre_db()
    print(f'Cargados {len(books)} libros con portada desde Calibre.\n')

    # 3. Montar Kindle
    if not args.dry_run:
        ensure_kindle_mounted()
        print('Kindle montado ✓\n')

    # 4. Procesar cada libro
    ok = 0
    fail = 0
    skip = 0

    for fname in azw3_files:
        src = os.path.join(UPLOAD_DIR, fname)
        base = os.path.splitext(fname)[0]
        name = norm(base)

        match, score = best_match(name, books)
        if not match or score < args.min_score:
            print(f'[SKIP] {fname}')
            print(f'  Sin coincidencia en Calibre (score={score:.2f})\n')
            skip += 1
            continue

        print(f'[PROC] {fname}')
        print(f'  Match: {match["title"]} (score={score:.2f})')

        if args.dry_run:
            print(f'  [DRY-RUN] Se parcharía y subiría al Kindle\n')
            ok += 1
            continue

        # Copiar a /tmp para modificar
        tmp = os.path.join('/tmp', fname)
        shutil.copy2(src, tmp)

        # Incrustar portada
        cover = match['cover']
        print(f'  Incrustando portada...')
        res = subprocess.run(
            ['ebook-meta', tmp, '--cover', cover],
            capture_output=True, text=True
        )
        if res.returncode != 0:
            print(f'  ERROR portada: {res.stderr.strip()}')
            fail += 1
            os.remove(tmp)
            continue

        # Parchar cdetype
        print(f'  Parcheando cdetype...')
        if not patch_cdetype(tmp):
            print(f'  WARN: No se pudo parchar cdetype, subiendo de todos modos')

        # Subir al Kindle
        dst_uri = f'{KINDLE_MTP_DOCS}/{fname}'
        print(f'  Subiendo al Kindle...')
        subprocess.run(['gio', 'remove', dst_uri], capture_output=True)
        res = subprocess.run(['gio', 'copy', tmp, dst_uri], capture_output=True, text=True)
        if res.returncode != 0:
            print(f'  ERROR subiendo: {res.stderr.strip()}')
            fail += 1
        else:
            print(f'  ✓ OK\n')
            ok += 1

        os.remove(tmp)

    print(f'\n{"="*50}')
    print(f'RESULTADO: {ok} subidos, {skip} sin match, {fail} errores')
    print(f'Total AZW3: {len(azw3_files)}')
    if ok > 0:
        print(f'\nReinicia el Kindle para ver las carátulas.')


if __name__ == '__main__':
    main()
