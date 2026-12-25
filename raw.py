import sys; sys.path.insert(0,"app"); import skills,re
for u in ["https://opds.library.kiwix.org/catalog/v2/entries?count=50&name=wikipedia_en_all","https://opds.library.kiwix.org/catalog/v2/entries?count=3&lang=eng&category=wikipedia"]:
    try:
        b=skills.web(u,timeout=30).decode(); print(u,len(b)); print(b[:3500]); print(re.findall(r"<name>.*?</name>|<flavour>.*?</flavour>|href=\"[^\"]*zim[^\"]*\"[^>]*",b)[:40])
    except Exception as e: print(u,repr(e))
