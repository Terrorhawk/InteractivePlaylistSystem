"""Small, attribute-restricted formatting language for event offline notices."""
from html import escape
from html.parser import HTMLParser
import re
from markupsafe import Markup

_COLOR = re.compile(r'(?:#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?|[a-zA-Z]{1,20})')
_STYLE = re.compile(r'\s*color\s*:\s*([^;]+)\s*;?\s*', re.I)


class NoticeParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ('br', 'hr'):
            self.parts.append('<'+tag+'>')
            return
        if tag not in ('b', 'strong', 'i', 'em', 'u', 'p', 'span', 'font'):
            self.parts.append(escape(self.get_starttag_text()))
            return
        output = 'span' if tag == 'font' else tag
        style = ''
        if tag in ('span', 'font'):
            value = attrs.get('color', '') if tag == 'font' else ''
            match = _STYLE.fullmatch(attrs.get('style') or '')
            if match: value = match[1].strip()
            if _COLOR.fullmatch(value or ''):
                style = ' style="color:'+value+'"'
        self.parts.append('<'+output+style+'>')
        self.stack.append((tag, output))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in ('br', 'hr'): self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag not in ('b', 'strong', 'i', 'em', 'u', 'p', 'span', 'font', 'br', 'hr'):
            self.parts.append(escape('</'+tag+'>'))
            return
        for index in range(len(self.stack)-1, -1, -1):
            if self.stack[index][0] == tag:
                while len(self.stack) > index:
                    self.parts.append('</'+self.stack.pop()[1]+'>')
                break

    def handle_data(self, data):
        self.parts.append(escape(data).replace('\r\n', '\n').replace('\r', '\n').replace('\n', '<br>'))

    def result(self, text):
        self.feed(text)
        self.close()
        while self.stack: self.parts.append('</'+self.stack.pop()[1]+'>')
        return ''.join(self.parts)


def offline_html(text):
    return Markup(NoticeParser().result(str(text or '')))
