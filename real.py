import sys; sys.path.insert(0,"app"); import skills; import xml.etree.ElementTree as ET
for u in ["count=-1&lang=eng&category=wikipedia","count=50&q=simple%20wikipedia"]:
    for e in ET.fromstring(skills.web("https://opds.library.kiwix.org/catalog/v2/entries?"+u,timeout=30)).findall(".//{*}entry"):
        l=[x for x in e.findall("{*}link") if x.get("type")=="application/x-zim"]
        print("ROW",e.findtext("{*}name"),e.findtext("{*}flavour"),e.findtext("{*}articleCount"),l and (l[0].get("href").rsplit("/",1)[1],round(int(l[0].get("length"))/1e9,2)))
