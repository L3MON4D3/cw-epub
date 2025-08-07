from urllib.request import urlopen
from bs4 import BeautifulSoup, Doctype
from pprint import pp
import time
from ebooklib import epub
import json
import base64
import re
import os

backoff_s = 0.5

last_request_s = 0.0
def urlopen_backoff(url) :
    override_path = url.replace("https://", "./http-replaced/")
    override_name = override_path + "/data"
    
    try:
        f = open(override_name, "rb")
        print("override hit", f)
        return f.read()
    except:
        pass;

    fpath = url.replace("https://", "./httpcache/")
    fname = fpath + "/data"
    try:
        f = open(fname, "rb")
        print("cache hit", f)
        return f.read()
    except:
        pass;

    print("cache miss: ", url)
    global last_request_s

    now_s = time.time()
    delta_s = now_s - last_request_s
    if delta_s < backoff_s :
        wait_s = backoff_s - delta_s
        print(f"backing off for {wait_s} seconds.")
        time.sleep(wait_s)
    res = urlopen(url)
    last_request_s = time.time()

    try:
        os.makedirs(fpath)
    except:
        print(f"error creating path {fpath}")
        pass;

    res = res.read()
    with open(fname, "wb") as f:
        f.write(res)

    return res
    
def byline_to_authors_translators(byline_split) :
    listing_authors = True

    authors = []
    translators = []

    for s in byline_split :
        if s == "by" or s == " " or s == " and " :
            continue
        if s == ", translated by " :
            listing_authors = False
            continue

        if listing_authors :
            # some older articles list two authors as one author-tag with a joining " and ".
            authors += s.split(" and ")
        else :
            translators += s.split(" and ")

    return authors, translators
            

def next_joiner(s) :
    match s:
        case "":
            return ", and "
        case ", and ":
            return ", "
        case ", ":
            return ", "

class CWStory :
    def __init__(self, issuenum=None, title=None, authors=None, authorinfo=None, translators=None, content=None, content_url=None) :
        assert(issuenum != None)
        assert(title != None)
        assert(authors != None)
        assert(authorinfo != None)
        assert(translators != None)
        assert(content != None)
        assert(content_url != None)

        self.issuenum=issuenum
        self.title=title
        self.authors=authors
        self.authorinfo=authorinfo
        self.translators=translators
        self.content=content
        self.content_url=content_url

    @classmethod
    def from_website(cls, url) :
        res = urlopen_backoff(url)
        soup = BeautifulSoup(res, features="html.parser")

        title = soup.find("h1", class_="story-title balance-text").contents[0]
        issuedscr = soup.find("p", class_="issue-heading").string
        issue = re.match(r".*Issue\s+([\d]+)\s+.*", issuedscr).group(1)

        authorinfo = []
        for infodiv in soup.find_all("div", class_="m-a-box-container") :
            authorname = str(infodiv.find("a", class_="m-a-box-name-url").contents[0]).strip(" ")
            authorbio = "\n".join([str(p) for p in infodiv.find("div", class_="m-a-box-bio").find_all("p", recursive=False)])

            related_list = infodiv.find("div", class_="m-a-box-related-entries")
            other_cw_stories_url = []
            if related_list :
                for li in related_list.find_all("li") :
                    other_cw_stories_url.append(li.find("a").get("href"))

            authorinfo.append({
                    "name": authorname,
                    "bio": authorbio,
                    "other_stories": other_cw_stories_url
            })

        byline_split = soup.find("p", class_="story-author").strings
        authors, translators = byline_to_authors_translators(byline_split)

        text_div = soup.find("div", class_="story-text")
        # disable recursive to prevent descending into the author-info div.
        content = str(text_div)

        # sometimes the html is malformed (or not formed as we expect it), and this h3 is contained in a <p>.
        # In that case, just find it and delete it and anything behind it.
        delete_from_idx = content.find("<h3 class=\"about\">")
        if delete_from_idx > 0 :
            content = content[0:delete_from_idx]

        return cls(
            issuenum=issue,
            title=title,
            authors=authors,
            authorinfo=authorinfo,
            translators=translators,
            content=content,
            content_url=url
        )

    @classmethod
    def deserialize(cls, story_dict) :
        return cls(
            issuenum=story_dict["issuenum"],
            title=story_dict["title"],
            authors=story_dict["authors"],
            authorinfo=story_dict["authorinfo"],
            translators=story_dict["translators"],
            content=story_dict["content"],
            content_url=story_dict["content_url"]
        )
        
    def serialize(self) :
        return {
            "issuenum": self.issuenum,
            "title": self.title,
            "authors": self.authors,
            "authorinfo": self.authorinfo,
            "translators": self.translators,
            "content": self.content,
            "content_url": self.content_url
        }

    def authorstring(self) :
        author_string = ""
        join_string = ""
        for i in range(len(self.authors)-1, -1, -1) :
            author_string = self.authors[i] + join_string + author_string
            join_string = next_joiner(join_string)

        translator_string = ""
        join_string = ""
        for i in range(len(self.translators)-1, -1, -1) :
            translator_string = self.translators[i] + join_string + translator_string
            join_string = next_joiner(join_string)
        
        return author_string + (f", translated by {translator_string}" if translator_string != "" else "")

    def chapter(self, book, id) :
        chapter = epub.EpubHtml(title=self.title, file_name=f"{self.title}.xhtml", lang="en")

        soup = BeautifulSoup(self.content, features="html.parser")
        for (img_idx,img_tag) in enumerate(soup.find_all("img")) :
            url_content_relative = img_tag.get("src")

            if url_content_relative[0:8] != "https://" :
                # link relative or absolute to website.
                if url_content_relative[0:1] == "/" :
                    url_content_relative = "https://clarkesworldmagazine.com" + url_content_relative
                else :
                    url_content_relative = self.content_url + "/" + url_content_relative

            url_complete = url_content_relative
            img = urlopen_backoff(url_complete)
            
            img_uid = f"{id}-{img_idx}"
            img_ebook_path = f"img-{img_uid}.jpg"
            book.add_item(epub.EpubImage(
                uid=img_uid,
                file_name=img_ebook_path,
                media_type="image/jpg",
                content=img,
            ))

            img_tag["src"] = img_ebook_path

        for a_tag in soup.find_all("a") :
            link_target = a_tag.get("href")
            if link_target and link_target[0:8] != "https://" :
                # link relative or absolute to website.
                if link_target[0:1] == "/" :
                    link_target = "https://clarkesworldmagazine.com" + link_target
                else :
                    link_target = self.content_url + "/" + link_target
                a_tag["href"] = link_target

        for external_ob in soup.find_all("object") :
            external_ob.extract()
            
        authorstring = self.authorstring()
        chapter.content = f"<h1>{self.title}</h1>\n<h4>{authorstring}</h4>\n" + str(soup)

        n_authors = len(self.authorinfo)
        authorabout = f"<h2>About the Author{"s" if n_authors > 1 else ""}</h2>"

        for info in self.authorinfo :
            authorabout += f"<h3>{info["name"]}</h3>"
            authorabout += info["bio"]

            if len(info["other_stories"]) == 0 :
                continue
            authorabout += "<ul>"
            for story_url in info["other_stories"] :
                story = CWStory.from_website(story_url)
                authorabout += f"<li><a href=\"{story_url}\">{story.title} (#{story.issuenum:0>4})</a></li>"
            authorabout += "</ul>"
                
        chapter.content += authorabout

        style = '''
@namespace epub "http://www.idpf.org/2007/ops";

hr {
    width: 10%;
    margin-left: 45%;
    margin-top: 2em;
    margin-bottom: 2em;
    border: none;
    border-top: .2em solid #ddd;
}

p.question {
    font-weight: bold;
}

p {
    margin-bottom: .5em;
}
p.two-line-above {
    margin-top: 2em;
}
'''
        css = epub.EpubItem(uid=f"{id}-css", file_name=f"{id}.css", media_type="text/css", content=style)
        chapter.add_item(css)
        book.add_item(css)

        return chapter

monthname_to_num = {
    "January": 1,
    "February": 2,
    "March": 3,
    "April": 4,
    "May": 5,
    "June": 6,
    "July": 7,
    "August": 8,
    "September": 9,
    "October": 10,
    "November": 11,
    "December": 12,
}


class CWIssue :
    def __init__(self, issuenum=None, fiction_stories=None, nonfiction_stories=None, cover_name=None, cover_artist=None, cover=None, date=None) :
        assert(issuenum != None)
        assert(fiction_stories != None)
        assert(nonfiction_stories != None)
        assert(cover_name != None)
        assert(cover_artist != None)
        assert(cover != None)
        assert(date != None)

        self.issuenum = issuenum
        self.fiction_stories = fiction_stories
        self.nonfiction_stories = nonfiction_stories
        self.cover_name = cover_name
        self.cover_artist = cover_artist
        self.cover = cover
        self.date = date
    
    @classmethod
    def from_website(cls, issuenum) :
        url = f"https://clarkesworldmagazine.com/prior/issue_{issuenum:0>2}"
        res = urlopen_backoff(url)
        soup = BeautifulSoup(res, features="html.parser")

        datematch = re.match(r".*\s+([^\s]+)\s+(\d{4})$", str(soup.find("h1", class_="issue").contents[0]))
        assert(datematch)
        monthnum = monthname_to_num[datematch.group(1)]
        year = datematch.group(2)

        f_p = soup.find("p", class_="section", string="FICTION")
        assert(f_p)
        fiction_div = f_p.parent
        assert(fiction_div)
        fiction_stories = [CWStory.from_website(p.a.get("href")) for p in fiction_div.find_all("p", class_="story")]

        nf_p = soup.find("p", class_="section", string="NON-FICTION")
        nonfiction_stories = []
        if nf_p :
            nonfiction_div = nf_p.parent
            assert(nonfiction_div)
            nonfiction_stories += [CWStory.from_website(p.a.get("href")) for p in nonfiction_div.find_all("p", class_="story")]

        cover_p = soup.find("p", class_="section", string="COVER ART")
        assert(cover_p)
        cover_div = cover_p.parent
        assert(cover_div)
        cover_name = cover_div.find("p", class_="story").a.contents[0]
        cover_artist = cover_div.find("span", class_="authorname").contents[0]

        img = urlopen_backoff(soup.find("meta", property="og:image").get("content"))
        cover = img

        return cls(
            issuenum=issuenum,
            fiction_stories=fiction_stories,
            nonfiction_stories=nonfiction_stories,
            cover_name=cover_name,
            cover_artist=cover_artist,
            cover=cover,
            # https://www.w3.org/TR/epub-33/#sec-opf-dcdate
            # https://www.w3.org/TR/NOTE-datetime
            # Should be valid :)
            date=f"{year}-{monthnum}"
        )


    @classmethod
    def deserialize(cls, issue_dict) :
        return cls(
            date=issue_dict["date"],
            issuenum=issue_dict["issuenum"],
            fiction_stories=[CWStory.deserialize(story_dict) for story_dict in issue_dict["fiction_stories"]],
            nonfiction_stories=[CWStory.deserialize(story_dict) for story_dict in issue_dict["nonfiction_stories"]],
            cover_name=issue_dict["cover_name"],
            cover_artist=issue_dict["cover_artist"],
            cover=base64.b64decode(issue_dict["cover"])
        )

    def serialize(self) :
        return {
            "date": self.date,
            "issuenum": self.issuenum,
            "fiction_stories": [story.serialize() for story in self.fiction_stories],
            "nonfiction_stories": [story.serialize() for story in self.nonfiction_stories],
            "cover_name": self.cover_name,
            "cover_artist": self.cover_artist,
            "cover": base64.b64encode(self.cover).decode("ascii")
        }

    def gen_ebook(self, epub_fname) :
        book = epub.EpubBook()
        book.set_identifier(f"cw_{self.issuenum}")
        book.set_title(f"Clarkesworld #{self.issuenum:0>4}")
        book.set_language("en")
        book.add_author("Neil Clarke")

        book.add_metadata(None, 'meta', 'Clarkesworld', {'property': 'belongs-to-collection', 'id': 'c02'})
        book.add_metadata(None, 'meta', 'set', {'refines': '#c02', 'property': 'collection-type'})
        book.add_metadata(None, 'meta', f"{self.issuenum:0>4}", {'refines': '#c02', 'property': 'group-position'})

        book.add_metadata("DC", 'date', self.date, None)

        book.set_cover("cover.jpg", self.cover)

        fiction_chapters = [story.chapter(book, f"fiction-{idx}") for (idx,story) in enumerate(self.fiction_stories)]
        nonfiction_chapters = [story.chapter(book, f"nonfiction-{idx}") for (idx,story) in enumerate(self.nonfiction_stories)]

        for chapter in fiction_chapters+nonfiction_chapters:
            book.add_item(chapter)

        book.toc = (
            (epub.Section("Fiction"), fiction_chapters),
            (epub.Section("Nonfiction"), nonfiction_chapters) if len(nonfiction_chapters) > 0 else None
        )

        book.add_item(epub.EpubNcx())
        book.add_item(epub.EpubNav(title="Table of Contents"))

        style = '''
@namespace epub "http://www.idpf.org/2007/ops";

span {
        font-weight: bold;
}
ol {
        list-style-type: none;
        padding-inline-start: 0;
        padding-left: .5em;
}
'''
        # add css file
        nav_css = epub.EpubItem(uid="style_nav", file_name="static/nav.css", media_type="text/css", content=style)
        book.add_item(nav_css)

        nav = book.get_item_with_id("nav")
        nav.add_item(nav_css)

        book.spine = ["cover", "nav"] + fiction_chapters + nonfiction_chapters

        # book.spine = ["nav", c1]
        epub.write_epub(epub_fname, book, {})

# issue = CWIssue.from_website(10)
# pp(issue.serialize())

# CWStory.from_website("https://clarkesworldmagazine.com/bao_01_16/")

for issuenr in range(178,226+1) :
    issue = None
    pp(issuenr)
    cache_fname = f'issuedata/{issuenr:0>4}.json'
    try:
        with open(cache_fname, 'r', encoding='utf-8') as f:
            print("found in cache.")
            issue_data = json.load(f)
            issue = CWIssue.deserialize(issue_data)
    except FileNotFoundError:
        print("getting from website.")
        issue=CWIssue.from_website(issuenr)
        # store to cache.
        with open(cache_fname, 'w', encoding='utf-8') as f:
            json.dump(issue.serialize(), f, ensure_ascii=False, indent=4)

    issue.gen_ebook(f"issues/{issuenr:0>4}.epub")

# for issuenr in range(1, 226+1) :
    # print(f"Handling issue {issuenr:0>4}.")
    # issue = CWIssue.from_website(issuenr)
    # with open(f'issuedata/{issuenr:0>4}.json', 'w', encoding='utf-8') as f:
        # json.dump(issue.serialize(), f, ensure_ascii=False, indent=4)

# CWStory("https://clarkesworldmagazine.com/tashiro_07_25")
# pp(CWStory("https://clarkesworldmagazine.com/teryna_07_25/").author)
# pp(CWStory("https://clarkesworldmagazine.com/teryna_07_25/").translator)
