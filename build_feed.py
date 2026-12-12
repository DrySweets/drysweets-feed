#!/usr/bin/env python3
"""DrySweets product feeds: Google Merchant Center, Kaina24.lt, Kainos.lt.

Reads the public Hostinger store API and writes:
  public/google.xml   (Google Merchant Center, RSS 2.0)
  public/kaina24.xml  (Kaina24.lt format)
  public/kainos.xml   (Kainos.lt format, https://www.kainos.lt/xml-dokumentacija)
  public/index.html

Standard library only. Exits with an error (and writes nothing) if the store
data looks wrong, so the last good feed stays online.
"""
import html
import json
import os
import re
import sys
import time
import urllib.request
from xml.sax.saxutils import escape

STORE = "store_01HAFG4RQVGCMXD4E8AJ103YGS"
API = f"https://api-ecommerce.hostinger.com/store/{STORE}"
SITE = "https://drysweets.com"
BRAND = "DrySweets"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "public")
MIN_PRODUCTS = 10

# Shipping (store rules, section 5): LT parcel lockers 3.80 EUR, free from 20 EUR.
SHIP_PRICE, FREE_FROM, SHIP_DAYS = 3.80, 20.00, "1-5"

# Google ids already approved in Merchant Center; ids must stay stable.
ID_OVERRIDE = {
    "liofilizuotos-prieskonines-zoleles-svogunu-laiskai-petrazoles-ir-krapai":
        "liofilizuotos-prieskonines-zoleles",
}

# Store collections -> site category page (first match wins).
CATEGORIES = [
    ("Saldumynai", "Saldumynai", "/saldumynai",
     "Food, Beverages & Tobacco > Food Items > Candy & Chocolate"),
    ("Prieskoniai", "Prieskoniai", "/prieskoniai",
     "Food, Beverages & Tobacco > Food Items > Seasonings & Spices > Herbs & Spices"),
    ("Uogos", "Uogos", "/uogos",
     "Food, Beverages & Tobacco > Food Items > Fruits & Vegetables"),
    ("Vaisiai", "Vaisiai ir daržovės", "/vaisiai-ir-darzoves",
     "Food, Beverages & Tobacco > Food Items > Fruits & Vegetables"),
    ("Daržovės", "Vaisiai ir daržovės", "/vaisiai-ir-darzoves",
     "Food, Beverages & Tobacco > Food Items > Fruits & Vegetables"),
]
DEFAULT_CAT = CATEGORIES[3]


def get(path):
    req = urllib.request.Request(API + path, headers={
        "User-Agent": "Mozilla/5.0 (product-feed-builder)",
        "Accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:  # network / rate limit: retry, then fail
            if attempt == 2:
                raise SystemExit(f"API error {path}: {e}")
            time.sleep(10 * (attempt + 1))


def plain(desc):
    """Lithuanian part of the description as plain text."""
    h = desc.split("<hr")[0]
    h = re.sub(r"</(p|h\d|li|tr)>", " \n", h)
    h = re.sub(r"<(td|th)[^>]*>", " ", h)
    t = html.unescape(re.sub(r"<[^>]+>", " ", h))
    t = re.sub(r"[ \t ]+", " ", t)
    return re.sub(r"\s*\n\s*", " ", t).strip()[:4900]


def money(cents):
    return f"{cents / 100:.2f}"


def size_label(v):
    t = (v.get("title") or "").strip().rstrip(".").strip()
    return "" if t.lower() in ("", "default") else t


def cdata(s):
    return "<![CDATA[" + str(s).replace("]]>", "]]]]><![CDATA[>") + "]]>"


def build():
    products = get("/products?limit=100&offset=0")["products"]
    cols = {c["id"]: c["title"] for c in get("/collections")["collections"]}
    if len(products) < MIN_PRODUCTS:
        raise SystemExit(f"Only {len(products)} products returned, refusing to publish")

    items = []
    for p in products:
        if not p.get("variants") or not p.get("slug"):
            continue
        names = [cols.get(c["collection_id"], "") for c in p.get("product_collections", [])]
        cat = next((c for c in CATEGORIES if c[0] in names), DEFAULT_CAT)
        imgs = [i["url"] for i in sorted(p.get("images", []), key=lambda i: i.get("order", 0))
                if i.get("type") == "image"] or [p.get("thumbnail")]
        variants = []
        for v in p["variants"]:
            pr = v["prices"][0]
            variants.append({
                "id": v["id"], "size": size_label(v),
                "price": pr["amount"], "sale": pr.get("sale_amount"),
                "in_stock": bool(p.get("is_available") and v.get("is_available")
                                 and p.get("purchasable", True)),
            })
        items.append({"slug": p["slug"], "title": p["title"].strip(), "desc": plain(p["description"]),
                      "link": f"{SITE}/{p['slug']}", "imgs": imgs, "cat": cat, "variants": variants})
    if len(items) < MIN_PRODUCTS:
        raise SystemExit("Too few valid products, refusing to publish")
    return items


def google_xml(items):
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:g="http://base.google.com/ns/1.0"><channel>',
           f"<title>{BRAND}</title><link>{SITE}</link><description>{BRAND} prekės</description>"]
    for it in items:
        avail = [v for v in it["variants"] if v["in_stock"]] or it["variants"]
        v = min(avail, key=lambda v: v["price"])  # page shows the lowest price
        title = it["title"] + (f", {v['size']}" if v["size"] else "")
        f = {
            "g:id": ID_OVERRIDE.get(it["slug"], it["slug"]),
            "g:title": title[:150], "g:description": it["desc"], "g:link": it["link"],
            "g:image_link": it["imgs"][0],
            "g:availability": "in_stock" if v["in_stock"] else "out_of_stock",
            "g:price": f"{money(v['price'])} EUR", "g:brand": BRAND,
            "g:identifier_exists": "no", "g:condition": "new",
            "g:google_product_category": it["cat"][3], "g:product_type": it["cat"][1],
        }
        if v["sale"]:
            f["g:sale_price"] = f"{money(v['sale'])} EUR"
        out.append("<item>")
        out += [f"<{k}>{escape(str(val))}</{k}>" for k, val in f.items()]
        out += [f"<g:additional_image_link>{escape(u)}</g:additional_image_link>" for u in it["imgs"][1:11]]
        out.append("</item>")
    out.append("</channel></rss>")
    return "\n".join(out) + "\n"


def offers(items):
    """One offer per in-stock variant: (item, variant, stable id, title, price in cents)."""
    for it in items:
        for v in it["variants"]:
            if not v["in_stock"]:
                continue
            vid = it["slug"] + ("-" + re.sub(r"[^a-z0-9]+", "", v["size"].lower()) if len(it["variants"]) > 1 else "")
            title = it["title"] + (f", {v['size']}" if v["size"] else "")
            yield it, v, vid, title, v["sale"] or v["price"]  # price the buyer pays


def kaina24_xml(items):
    out = ['<?xml version="1.0" encoding="UTF-8"?>', "<products>"]
    for it, v, vid, title, price in offers(items):
        ship = "0.00" if price / 100 >= FREE_FROM else f"{SHIP_PRICE:.2f}"
        out += [f'<product id="{escape(vid)}">',
                f"<title>{cdata(title)}</title>",
                f"<price>{money(price)}</price>",
                "<condition>new</condition>",
                f"<manufacturer>{cdata(BRAND)}</manufacturer>",
                f"<image_url>{cdata(it['imgs'][0])}</image_url>"]
        if len(it["imgs"]) > 1:
            out.append("<additional_images>" + "".join(
                f"<image>{cdata(u)}</image>" for u in it["imgs"][1:11]) + "</additional_images>")
        out += [f"<product_url>{cdata(it['link'])}</product_url>",
                f"<category_name>{cdata(it['cat'][1])}</category_name>",
                f"<category_link>{cdata(SITE + it['cat'][2])}</category_link>",
                f"<description>{cdata(it['desc'])}</description>",
                "<delivery><parcel_locker_delivery>"
                f"<working_days>{SHIP_DAYS}</working_days><price>{ship}</price>"
                "</parcel_locker_delivery></delivery>",
                "</product>"]
    out.append("</products>")
    return "\n".join(out) + "\n"


def kainos_xml(items):
    out = ['<?xml version="1.0" encoding="UTF-8"?>', "<products>"]
    for it, v, vid, title, price in offers(items):
        out += [f'<product id="{escape(vid)}">',
                f"<id>{escape(vid)}</id>",
                f"<title>{cdata(title)}</title>",
                f"<item_price>{money(price)}</item_price>",
                f"<manufacturer>{cdata(BRAND)}</manufacturer>",
                f"<image_url>{cdata(it['imgs'][0])}</image_url>",
                f"<product_url>{cdata(it['link'])}</product_url>",
                f"<categories><category>{cdata('Maisto prekės/' + it['cat'][1])}</category></categories>"]
        if len(it["imgs"]) > 1:
            out.append("<additional_images>" + "".join(
                f"<image>{cdata(u)}</image>" for u in it["imgs"][1:11]) + "</additional_images>")
        if v["size"]:
            out.append(f'<specs><spec name="Talpa">{cdata(v["size"])}</spec></specs>')
        out += [f"<delivery_text>{cdata(SHIP_DAYS + ' d. d.')}</delivery_text>",
                f"<short_message>{cdata(f'Nemokamas pristatymas nuo {FREE_FROM:.0f} €')}</short_message>",
                "</product>"]
    out.append("</products>")
    return "\n".join(out) + "\n"


def main():
    items = build()
    os.makedirs(OUT, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    files = {
        "google.xml": google_xml(items),
        "kaina24.xml": kaina24_xml(items),
        "kainos.xml": kainos_xml(items),
        "index.html": ("<!doctype html><meta charset=utf-8><title>DrySweets feeds</title>"
                       f"<p>DrySweets prekių failai, atnaujinta {stamp}: "
                       '<a href="google.xml">google.xml</a>, <a href="kaina24.xml">kaina24.xml</a>, <a href="kainos.xml">kainos.xml</a></p>\n'),
    }
    for name, text in files.items():
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    print(f"{len(items)} products, {files['kaina24.xml'].count('<product ')} kaina24 offers, "
          f"{files['kainos.xml'].count('<product ')} kainos offers, {stamp}")


if __name__ == "__main__":
    sys.exit(main())
