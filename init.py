from urllib.request import urlopen
from bs4 import BeautifulSoup, Doctype
from pprint import pp
import time
from ebooklib import epub
import json
import pickle
import base64
import re

backoff_s = 0.5

last_request_s = 0.0
def urlopen_backoff(url) :
    global last_request_s

    now_s = time.time()
    delta_s = now_s - last_request_s
    if delta_s < backoff_s :
        wait_s = backoff_s - delta_s
        print(f"backing off for {wait_s} seconds.")
        time.sleep(wait_s)
    res = urlopen(url)
    last_request_s = time.time()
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
    def __init__(self, title=None, authors=None, translators=None, content=None, content_url=None) :
        assert(title != None)
        assert(authors != None)
        assert(translators != None)
        assert(content != None)
        assert(content_url != None)

        self.title=title
        self.authors=authors
        self.translators=translators
        self.content=content
        self.content_url=content_url

    @classmethod
    def from_website(cls, url) :
        with urlopen_backoff(url) as open_url:
            soup = BeautifulSoup(open_url, features="html.parser")

            title = soup.find("h1", class_="story-title balance-text").contents[0]

            byline_split = soup.find("p", class_="story-author").strings
            authors, translators = byline_to_authors_translators(byline_split)

            text_div = soup.find("div", class_="story-text")
            # disable recursive to prevent descending into the author-info div.
            content = [str(tag) for tag in text_div.find_all(["p", "hr", "ul"], recursive=False)]

            return cls(
                title=title,
                authors=authors,
                translators=translators,
                content=content,
                content_url=url
            )

    @classmethod
    def deserialize(cls, story_dict) :
        return cls(
            title=story_dict["title"],
            authors=story_dict["authors"],
            translators=story_dict["translators"],
            content=story_dict["content"],
            content_url=story_dict["content_url"]
        )
        
    def serialize(self) :
        return {
            "title": self.title,
            "authors": self.authors,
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
        
        return author_string + (f", translated_by {translator_string}" if translator_string != "" else "")

    def chapter(self, ebook, id) :
        chapter = epub.EpubHtml(title=self.title, file_name=f"{self.title}.xhtml", lang="en")
        content = "\n".join(self.content)

        soup = BeautifulSoup(content, features="html.parser")
        for (img_idx,img_tag) in enumerate(soup.find_all("img")) :
            url_content_relative = img_tag.get("src")
            url_complete = f"{self.content_url}/{url_content_relative}"
            img = urlopen_backoff(url_complete).read()
            
            img_uid = f"{id}-{img_idx}"
            img_ebook_path = f"img-{img_uid}.jpg"
            ebook.add_item(epub.EpubImage(
                uid=img_uid,
                file_name=img_ebook_path,
                media_type="image/jpg",
                content=img,
            ))

            img_tag["src"] = img_ebook_path
            
        authorstring = self.authorstring()
        pp(authorstring)
        chapter.content = f"<h1>{self.title}</h1>\n<h4>by {authorstring}</h4>\n" + str(soup)

        return chapter

class CWIssue :
    def __init__(self, issuenum=None, fiction_stories=None, nonfiction_stories=None, cover_name=None, cover_artist=None, cover=None) :
        assert(issuenum != None)
        assert(fiction_stories != None)
        assert(nonfiction_stories != None)
        assert(cover_name != None)
        assert(cover_artist != None)
        assert(cover != None)

        self.issuenum = issuenum
        self.fiction_stories = fiction_stories
        self.nonfiction_stories = nonfiction_stories
        self.cover_name = cover_name
        self.cover_artist = cover_artist
        self.cover = cover
    
    @classmethod
    def from_website(cls, issuenum) :
        url = f"https://clarkesworldmagazine.com/prior/issue_{issuenum:0>2}"
        with urlopen_backoff(url) as open_url:
            soup = BeautifulSoup(open_url, features="html.parser")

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
            cover = img.read()

            return cls(
                issuenum=issuenum,
                fiction_stories=fiction_stories,
                nonfiction_stories=nonfiction_stories,
                cover_name=cover_name,
                cover_artist=cover_artist,
                cover=cover
            )
    @classmethod
    def deserialize(cls, issue_dict) :
        return cls(
            issuenum=issue_dict["issuenum"],
            fiction_stories=[CWStory.deserialize(story_dict) for story_dict in issue_dict["fiction_stories"]],
            nonfiction_stories=[CWStory.deserialize(story_dict) for story_dict in issue_dict["nonfiction_stories"]],
            cover_name=issue_dict["cover_name"],
            cover_artist=issue_dict["cover_artist"],
            cover=base64.b64decode(issue_dict["cover"])
        )

    def serialize(self) :
        return {
            "issuenum": self.issuenum,
            "fiction_stories": [story.serialize() for story in self.fiction_stories],
            "nonfiction_stories": [story.serialize() for story in self.nonfiction_stories],
            "cover_name": self.cover_name,
            "cover_artist": self.cover_artist,
            "cover": base64.b64encode(self.cover).decode("ascii")
        }

    def gen_ebook(self) :
        book = epub.EpubBook()
        book.set_identifier(f"cw_{self.issuenum}")
        book.set_title(f"Clarkesworld Issue {self.issuenum}")
        book.set_language("en")

        book.set_cover("cover.jpg", self.cover)

        fiction_chapters = [story.chapter(book, f"fiction-{idx}") for (idx,story) in enumerate(self.fiction_stories)]
        nonfiction_chapters = [story.chapter(book, f"nonfiction-{idx}") for (idx,story) in enumerate(self.nonfiction_stories)]

        for chapter in fiction_chapters+nonfiction_chapters:
            book.add_item(chapter)

        book.toc = (
            (epub.Section("Fiction"), fiction_chapters),
            (epub.Section("Nonfiction"), nonfiction_chapters),
        )

        book.add_item(epub.EpubNcx())
        book.add_item(epub.EpubNav())

        style = "BODY {color: white;}"
        nav_css = epub.EpubItem(
            uid="style_nav",
            file_name="style/nav.css",
            media_type="text/css",
            content=style,
        )
        book.add_item(nav_css)

        book.spine = ["nav"] + fiction_chapters + nonfiction_chapters

        # book.spine = ["nav", c1]
        epub.write_epub("test.epub", book, {})

# issue = CWIssue.from_website(10)
# pp(issue.serialize())

for issuenr in range(222,223) :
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

    issue.gen_ebook()

# for issuenr in range(1, 226+1) :
    # print(f"Handling issue {issuenr:0>4}.")
    # issue = CWIssue.from_website(issuenr)
    # with open(f'issuedata/{issuenr:0>4}.json', 'w', encoding='utf-8') as f:
        # json.dump(issue.serialize(), f, ensure_ascii=False, indent=4)

# CWStory("https://clarkesworldmagazine.com/tashiro_07_25")
# pp(CWStory("https://clarkesworldmagazine.com/teryna_07_25/").author)
# pp(CWStory("https://clarkesworldmagazine.com/teryna_07_25/").translator)
