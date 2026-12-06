#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
prepare_photos.py — собирает полноразмерные версии фото и прописывает их в index.html.

Зачем: на imgbb (i.ibb.co) все кадры лежат 640 px по длинной стороне — именно
поэтому в полноэкранном просмотре они мыльные. Скрипт берёт ОРИГИНАЛЫ с диска,
делает аккуратные веб-версии (WebP, длинная сторона до --max, по умолчанию
2000 px) и заполняет блок `hq` в index.html. Сайт сам начнёт брать HQ-файлы.

Использование:
    python prepare_photos.py --src "C:/Users/obito/Pictures/SPB"
    python prepare_photos.py --src "C:/Photos" --max 2400 --quality 88
    python prepare_photos.py --src "C:/Photos" --dry-run      # только отчёт

Файлы-оригиналы скрипт находит по имени, как оно было на imgbb:
    DSC03563.jpg, PXL-20260811-173835331.jpg, 20261004-125800-COLLAGE.jpg ...
Регистр букв и расширение (.jpg/.jpeg/.png/.webp/.tif) не важны — ищется по
имени без расширения, поэтому папки можно не переименовывать.

Если оригиналов на диске нет, скрипт просто перечислит, какие именно файлы
нужны (id -> имя), и ничего не изменит.

Требуется Pillow:  pip install pillow
HEIC/HEIF (фото с iPhone): pip install pillow-heif
"""

import argparse
import re
import sys
from pathlib import Path

try:
    from PIL import Image, ImageOps
except ImportError:
    sys.exit("Нужен Pillow:  pip install pillow")

try:
    import pillow_heif  # необязательно — поддержка HEIC с iPhone
    pillow_heif.register_heif_opener()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".heic", ".heif", ".bmp"}

# Чтобы русский текст в отчёте не превращался в «кракозябры» в консоли.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HQ_START = "/* HQ:START */"
HQ_END = "/* HQ:END */"


def parse_img_map(html: str):
    """Возвращает [(id, url), ...] из объекта `var img = { ... }`."""
    block = re.search(r"var\s+img\s*=\s*\{(.*?)\};", html, re.S)
    if not block:
        sys.exit("Не нашёл в index.html объект `var img = {...}`.")
    pairs = []
    for m in re.finditer(r'(\d+)\s*:\s*"([^"]+)"', block.group(1)):
        pairs.append((int(m.group(1)), m.group(2)))
    return pairs


def filename_of(url: str) -> str:
    name = url.split("?")[0].split("/")[-1]
    try:
        from urllib.parse import unquote
        name = unquote(name)
    except Exception:
        pass
    return name


COPY_PAREN = re.compile(r"\s*\(\d+\)\s*$")
COPY_TAIL = re.compile(r"[\s_\-~]+\d{1,2}$")
NON_ALNUM = re.compile(r"[^0-9a-zа-я]")


def canon(name: str) -> str:
    """Ключ сравнения имён.

    Приводит к одному виду варианты одного и того же файла:
        DSC_0116 (1).jpeg  ==  DSC-0116-1.jpg  ->  "dsc0116"
        5473 (1).jpeg      ==  5473-1.jpg      ->  "5473"
        6790~2 (1).jpeg    ==  6790-2-1.jpg    ->  "67902"
        20260921_081021-COLLAGE~2.jpg == 20260921-081021-COLLAGE.jpg
    """
    stem = Path(name).stem.lower()
    for _ in range(3):
        new = COPY_PAREN.sub("", stem)
        new = COPY_TAIL.sub("", new)
        if new == stem:
            break
        stem = new
    return NON_ALNUM.sub("", stem)


def build_source_index(src_dir: Path):
    """Индексы источников: по каноническому имени и по полному имени."""
    by_canon, by_name = {}, {}
    for p in src_dir.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in PHOTO_EXT:
            continue
        by_name.setdefault(p.name.lower(), p)
        by_canon.setdefault(canon(p.name), p)
    return by_name, by_canon


def find_source(expected: str, by_name, by_canon):
    low = expected.lower()
    if low in by_name:
        return by_name[low]
    return by_canon.get(canon(expected))


def render_hq_block(entries):
    lines = []
    for photo_id in sorted(entries):
        e = entries[photo_id]
        if e.get("md"):
            lines.append(
                f'  {photo_id}: {{ src: "{e["src"]}", w: {e["w"]}, md: "{e["md"]}", mw: {e["mw"]} }},'
            )
        else:
            lines.append(f'  {photo_id}: {{ src: "{e["src"]}", w: {e["w"]} }},')
    return "\n" + "\n".join(lines) + "\n" if lines else "\n"


def resize_to(im, max_side):
    """Уменьшает по длинной стороне; никогда не увеличивает."""
    w, h = im.size
    if max(w, h) <= max_side:
        return im
    scale = max_side / max(w, h)
    return im.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)


def main():
    ap = argparse.ArgumentParser(description="Готовит HQ-версии фото и прописывает их в index.html")
    ap.add_argument("--src", required=True, help="папка с оригиналами (ищет рекурсивно)")
    ap.add_argument("--html", default=None, help="html-файл (по умолчанию index.html рядом со скриптом)")
    ap.add_argument("--out", default="photos", help="куда класть веб-версии (по умолчанию photos/)")
    ap.add_argument("--max", type=int, default=2000, help="длинная сторона, px (по умолчанию 2000)")
    ap.add_argument("--quality", type=int, default=88, help="качество WebP 1-100 (по умолчанию 88)")
    ap.add_argument("--dry-run", action="store_true", help="только отчёт, файлы не менять")
    args = ap.parse_args()

    html_path = Path(args.html) if args.html else BASE_DIR / "index.html"
    src_dir = Path(args.src).expanduser()

    if not html_path.exists():
        sys.exit(f"Нет файла {html_path}")
    if not src_dir.is_dir():
        sys.exit(f"Нет папки с оригиналами: {src_dir}")

    html = html_path.read_text(encoding="utf-8")
    photos = parse_img_map(html)
    by_name, by_canon = build_source_index(src_dir)

    out_dir = (BASE_DIR / args.out).resolve()
    if not args.dry_run:
        out_dir.mkdir(parents=True, exist_ok=True)

    entries, missing, done = {}, [], []

    for photo_id, url in photos:
        expected = filename_of(url)
        found = find_source(expected, by_name, by_canon)
        if not found:
            missing.append((photo_id, expected))
            continue

        try:
            with Image.open(found) as raw:
                im = ImageOps.exif_transpose(raw)
                if im.mode in ("RGBA", "LA", "P"):
                    im = im.convert("RGBA")
                    bg = Image.new("RGB", im.size, (255, 255, 255))
                    bg.paste(im, mask=im.split()[-1])
                    im = bg
                elif im.mode != "RGB":
                    im = im.convert("RGB")

                src_w, src_h = im.size

                big = resize_to(im, args.max)
                big_w, big_h = big.size
                big_name = f"{photo_id:03d}-{big_w}.webp"
                big_path = out_dir / big_name
                if not args.dry_run:
                    big.save(big_path, "WEBP", quality=args.quality, method=6)

                entry = {
                    "src": big_path.relative_to(BASE_DIR).as_posix(),
                    "w": big_w,
                }

                # Промежуточный размер: мобильным сеткам хватает 1200 px.
                if min(args.max, 1200) < max(im.size) and big_w > 640:
                    mid = resize_to(im, min(1200, args.max))
                    mid_w = mid.size[0]
                    if mid_w < big_w:
                        mid_name = f"{photo_id:03d}-{mid_w}.webp"
                        mid_path = out_dir / mid_name
                        if not args.dry_run:
                            mid.save(mid_path, "WEBP", quality=args.quality, method=6)
                        entry["md"] = mid_path.relative_to(BASE_DIR).as_posix()
                        entry["mw"] = mid_w

                entries[photo_id] = entry
                size_kb = (big_path.stat().st_size / 1024) if (not args.dry_run and big_path.exists()) else 0
                done.append((photo_id, found.name, (src_w, src_h), (big_w, big_h), size_kb))
        except Exception as exc:
            print(f"  ! id {photo_id}: не удалось обработать {found.name} — {exc}")

    print()
    print(f"Источник: {src_dir}")
    print(f"Найдено оригиналов: {len(done)} из {len(photos)}")
    if done:
        print(f"{'id':>4}  {'файл':<44} {'оригинал':>12} -> {'веб':>11}  {'размер':>9}")
        for photo_id, name, before, after, size_kb in done:
            b = f"{before[0]}x{before[1]}"
            a = f"{after[0]}x{after[1]}"
            kb = f"{size_kb:.0f} KB" if size_kb else "—"
            print(f"{photo_id:>4}  {name[:44]:<44} {b:>12} -> {a:>11}  {kb:>9}")

    if missing:
        print()
        print("Не найдены оригиналы (эти кадры останутся в 640 px):")
        for photo_id, name in missing:
            print(f"  id {photo_id:>2}  ->  {name}")

    if args.dry_run:
        print("\n--dry-run: ничего не записано.")
        return

    if not entries:
        print("\nНечего прописывать в index.html.")
        return

    block = render_hq_block(entries)
    pattern = re.compile(re.escape(HQ_START) + r".*?" + re.escape(HQ_END), re.S)
    if not pattern.search(html):
        sys.exit("В index.html нет маркеров /* HQ:START */ … /* HQ:END */")
    html_new = pattern.sub(HQ_START + block + HQ_END, html, count=1)
    html_path.write_text(html_new, encoding="utf-8")

    total_mb = sum(size_kb for *_, size_kb in done) / 1024
    print(f"\nГотово: {len(entries)} HQ-файлов в {out_dir}, всего {total_mb:.1f} MB.")
    print(f"index.html обновлён: {html_path}")
    print("Проверьте страницу в браузере (Ctrl+F5).")


if __name__ == "__main__":
    main()
