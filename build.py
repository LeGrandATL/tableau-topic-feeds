"""Build static RSS feeds for Tableau's seven topic pages and recent All Stories."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import format_datetime
from html import escape
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urljoin, urlsplit
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
from PIL import Image, ImageOps
from hashlib import sha256
import os

BLOG = "https://www.tableau.com/blog/"
BASE = "https://legrandatl.github.io/tableau-topic-feeds/"
TOPICS = {"tableau-next": "Tableau Next", "cloud": "Tableau Cloud", "server": "Tableau Server",
          "tableau-desktop": "Tableau Desktop", "releases": "Tableau Releases",
          "tableau-public": "Tableau Public", "community": "Tableau Community"}
SOURCES = {**{k: BLOG+k for k in TOPICS},
           **{f"all{i}": BLOG+"all-stories"+(f"?page={i}" if i else "") for i in range(6)}}
CACHE = Path(".cache/metadata.json")
OUT = Path("public")
NS = {"media": "http://search.yahoo.com/mrss/", "dc": "http://purl.org/dc/elements/1.1/",
      "atom": "http://www.w3.org/2005/Atom", "content": "http://purl.org/rss/1.0/modules/content/"}
for key, value in NS.items():
    ET.register_namespace(key, value)

def get(url):
    if urlsplit(url).netloc != "www.tableau.com" or not url.startswith("https://"):
        raise ValueError("Expected a public Tableau URL")
    return subprocess.check_output(["curl", "-fsSL", "--proto-redir", "=https", "--max-redirs", "3", "--compressed", "--max-time", "25",
        "--max-filesize", "16000000", "--retry", "1", "--", url])

def text(node):
    return " ".join(node.stripped_strings) if node else ""

def date_value(value):
    try:
        # Tableau lists calendar dates without times. Noon UTC preserves the US date.
        return datetime.strptime(value.strip(), "%B %d, %Y").replace(hour=12, tzinfo=timezone.utc)
    except ValueError:
        return None

def parse(source):
    url = SOURCES[source]
    doc = BeautifulSoup(get(url).decode("utf-8"), "html.parser")
    rows = []
    for card in doc.select(".card__inner"):
        a = card.select_one(".card__title a[href]")
        image = card.select_one(".card__thumbnail img[src]")
        if not a or not text(a):
            continue
        link = urljoin(url, a["href"]).split("?")[0].split("#")[0].rstrip("/")
        if not link.startswith(BLOG):
            continue
        rows.append(dict(link=link, title=text(a), thumb=urljoin(url, image["src"]) if image else "",
                         summary=text(card.select_one(".card__summary")),
                         author=text(card.select_one(".card__attribution-author")),
                         label=text(card.select_one(".card__label")),
                         date=text(card.select_one(".card__attribution-date"))))
    if not rows:
        raise RuntimeError("No article cards at "+url)
    return rows

def merge():
    records = {}
    with ThreadPoolExecutor(3) as pool:
        for source, rows in zip(SOURCES, pool.map(parse, SOURCES)):
            print(source, len(rows))
            for row in rows:
                record = records.setdefault(row["link"], dict(topics=[], recent=False))
                for k,v in row.items():
                    if not record.get(k):
                        record[k] = v
                if source in TOPICS:
                    if source not in record["topics"]:
                        record["topics"].append(source)
                else:
                    record["recent"] = True
    return list(records.values())

def preview(url):
    """Cache only a small JPEG rendition. Publish it with the XML on Pages."""
    if not url:
        return None
    name = sha256(url.encode()).hexdigest()[:24] + ".jpg"
    path = CACHE.parent / name
    try:
        if not path.exists():
            with Image.open(BytesIO(get(url)), formats=("JPEG","PNG","GIF","WEBP")) as photo:
                if min(photo.size) < 100 or photo.width * photo.height > 36000000:
                    return None
                photo.thumbnail((640, 400), Image.Resampling.LANCZOS)
                scaled = ImageOps.exif_transpose(photo).convert("RGBA")
                background = Image.new("RGB", scaled.size, "white")
                background.paste(scaled, mask=scaled.getchannel("A"))
                buf = BytesIO()
                background.save(buf, format="JPEG", quality=85, optimize=True)
                tmp = path.with_suffix(f".{id(buf)}.tmp")
                tmp.write_bytes(buf.getvalue())
                os.replace(tmp, path)
        data = path.read_bytes()
        with Image.open(BytesIO(data), formats=("JPEG",)) as photo:
            width, height = photo.size
            photo.verify()
        (OUT / "previews" / name).write_bytes(data)
        return dict(url=BASE+"previews/"+name, type="image/jpeg", width=str(width),
                    height=str(height), fileSize=str(len(data)))
    except (OSError, ValueError, SyntaxError, subprocess.SubprocessError) as e:
        print("Preview unavailable",url,str(e))
        return None

def enrich(row, metadata):
    link, thumb = row["link"], row["thumb"]
    dt = date_value(row["date"]) or date_value(metadata.get(link,""))
    if not dt:
        try:
            article = BeautifulSoup(get(link).decode("utf-8"),"html.parser")
            when = text(article.select_one(".hero__eyebrow"))
            dt = date_value(when)
            if dt:
                metadata[link] = when
        except subprocess.SubprocessError:
            print("No date for", link)
    row["published"] = dt
    original = re.sub(r"/styles/[^/]+/public/", "/", thumb.split("?")[0])
    row["preview"] = preview(original) or preview(thumb)

def field(node, name, value, **attrs):
    if ":" in name:
        ns, tag = name.split(":")
        name = "{"+NS[ns]+"}"+tag
    ET.SubElement(node,name,attrs).text = value

def write_feed(slug, title, home, rows):
    root = ET.Element("rss",version="2.0")
    channel = ET.SubElement(root,"channel")
    field(channel,"title", title)
    field(channel,"link", home)
    field(channel,"description", "Unofficial index of public posts from "+home)
    field(channel,"language","en-US")
    field(channel,"atom:link",None,href=BASE+slug+".xml",rel="self",type="application/rss+xml")
    for row in rows:
        item = ET.SubElement(channel,"item")
        field(item,"title",row["title"])
        field(item,"link",row["link"])
        field(item,"guid",row["link"],isPermaLink="true")
        if row["published"]:
            field(item,"pubDate",format_datetime(row["published"],usegmt=True))
        if row["author"]:
            field(item,"dc:creator",row["author"])
        for category in dict.fromkeys([TOPICS[t] for t in row["topics"]]+[row["label"]]):
            if category:
                field(item,"category",category)
        big = sm = row["preview"]
        body = ""
        if big:
            field(item,"media:thumbnail",None,**{n:sm[n] for n in ("url","width","height")})
            field(item,"media:content",None,medium="image",isDefault="true",**big)
            field(item,"enclosure",None,url=big["url"],type=big["type"],length=big["fileSize"])
            body = ('<img class="webfeedsFeaturedVisual" src="'+escape(big["url"])+'" width="'+
                    big["width"]+'" height="'+big["height"]+'" alt="'+escape(row["title"])+'">')
        body += "<p>"+escape(row["summary"] or row["title"])+"</p>"
        field(item,"description",body)
        field(item,"content:encoded",body)
    ET.indent(root)
    path = OUT/(slug+".xml")
    ET.ElementTree(root).write(path,encoding="utf-8",xml_declaration=True)
    items = ET.parse(path).findall("./channel/item")
    images = len([i for i in items if i.find("media:thumbnail",NS) is not None])
    print(slug,len(items),"items,",images,"thumbnails")
    if not items or len({i.findtext("guid") for i in items})!=len(rows) or images < len(items)*0.9:
        raise RuntimeError("Feed checks failed for "+slug)
    return f'<li><a href="{slug}.xml">{escape(title)}</a> · {len(rows)} articles</li>'

def main():
    rows = merge()
    CACHE.parent.mkdir(exist_ok=True)
    (OUT / "previews").mkdir(parents=True,exist_ok=True)
    old = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    metadata = {k:v for k,v in old.items() if k.startswith(BLOG)}
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda row: enrich(row,metadata), rows))
    rows.sort(key=lambda r:r["published"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    feeds = [write_feed("tableau-blogs","Tableau Blogs",BLOG+"all-stories",rows),
             write_feed("all-stories","Tableau | All Stories",BLOG+"all-stories",[r for r in rows if r["recent"]]),
             write_feed("topics","Tableau | Seven Topics",BLOG[:-1],[r for r in rows if r["topics"]])]
    # Separate address for readers that cached the original feed before previews.
    write_feed("tableau","Tableau Blogs",BLOG+"all-stories",rows)
    for key,title in TOPICS.items():
        feeds.append(write_feed(key,title,SOURCES[key],[r for r in rows if key in r["topics"]]))
    (OUT/"index.html").write_text("""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tableau blog feeds</title><link rel="alternate" type="application/rss+xml" href="tableau-blogs.xml">
<style>body{font:17px/1.6 system-ui;margin:6vh auto;max-width:42rem;padding:0 5%;color:#18324a}
a{color:#0468a5}li{padding:.35em 0}h1,h2{line-height:1.25}small{color:#52697d}</style>
<h1>Tableau blog feeds</h1><p>For one subscription, copy the link to Tableau Blogs into your reader.
It combines six recent pages of All Stories with seven topic pages and removes repeated article URLs.</p>
<ul>""" + feeds[0] + "</ul><h2>Alternatives</h2><ul>"+"".join(feeds[1:])+
        '</ul><small>Unofficial feeds. Articles and original images come from the <a href="'+BLOG+'all-stories">Tableau Blog</a>. This site hosts small JPEG previews.</small></html>',encoding="utf-8")
    CACHE.write_text(json.dumps(metadata,sort_keys=True))

if __name__=="__main__":
    main()
