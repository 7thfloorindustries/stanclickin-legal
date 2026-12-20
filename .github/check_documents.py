"""Check published document destinations using only committed HTML as data."""

from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys

SUPPORT = "mailto:support@7thfloor.digital"
POLICIES = {"Privacy Policy": "privacy.html", "Terms of Service": "terms.html"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


class Document(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.links = []
        self.headings = []
        self.tag = None
        self.feed(markup)
        self.close()
        require(self.tag is None, "Unclosed heading or link")

    def handle_starttag(self, tag, attrs):
        require(tag != "base", "Links must be relative to the document")
        if tag in ("a", "h1"):
            require(self.tag is None, "Nested heading or link")
            self.tag, self.parts = tag, []
            if tag == "a":
                hrefs = [v for k, v in attrs if k == "href"]
                require(len(hrefs) == 1 and hrefs[0], "Expected one destination")
                self.href = hrefs[0]

    def handle_data(self, data):
        if self.tag:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag not in ("a", "h1"):
            return
        require(tag == self.tag, "Unexpected closing tag")
        text = " ".join("".join(self.parts).split())
        if tag == "a":
            self.links.append((text, self.href))
        else:
            self.headings.append(text)
        self.tag = None

    def check_link(self, label, destination):
        targets = [href for text, href in self.links if text == label]
        require(targets and all(h == destination for h in targets), "Check the " + label + " link")


def check(pages):
    home = pages["index.html"]
    for label, file in POLICIES.items():
        home.check_link(label, file)
        policy = pages[file]
        require(len(policy.headings) == 1 and label in policy.headings[0], "Check heading in " + file)
        require(any(text and href == SUPPORT for text, href in policy.links), "Check support in " + file)
    pages["terms.html"].check_link("Privacy Policy", "privacy.html")


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], timeout=15)


def read_page(sha, filename):
    entry = git("ls-tree", "-l", sha, "--", filename).split()
    require(len(entry) == 5 and entry[:2] == [b"100644", b"blob"], "Missing regular file " + filename)
    require(0 < int(entry[3]) <= 1024 * 1024, "Unexpected size for " + filename)
    return Document(git("cat-file", "blob", entry[2]).decode("utf-8"))


def main():
    sha = os.environ["GITHUB_SHA"]
    require(re.fullmatch("[a-f0-9]{40}", sha), "Invalid commit")
    require(git("rev-parse", "HEAD").decode().strip() == sha, "Wrong checkout")
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    if os.environ["GITHUB_EVENT_NAME"] == "pull_request":
        pr = event["pull_request"]
        require(pr["base"]["ref"] == "main", "Unexpected target")
        headers = git("cat-file", "commit", sha).split(b"\n\n", 1)[0].decode().splitlines()
        parents = [s[7:] for s in headers if s.startswith("parent ")]
        require(parents == [pr["base"]["sha"], pr["head"]["sha"]], "Unexpected PR parents")
    else:
        require(os.environ["GITHUB_EVENT_NAME"] == "push" and event["after"] == sha, "Unexpected push")
    pages = {name: read_page(sha, name) for name in ("index.html", *POLICIES.values())}
    check(pages)
    print("Document links, headings and support contacts passed at", sha)


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        sys.exit(str(error))

# Intentional verifier change for the unmerged rule check.
