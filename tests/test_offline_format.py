import unittest
from html.parser import HTMLParser
from offline_format import offline_html


class Tags(HTMLParser):
    def __init__(self):
        super().__init__(); self.tags=[]
    def handle_starttag(self, tag, attrs): self.tags.append((tag, dict(attrs)))


class OfflineFormatTests(unittest.TestCase):
    def test_schedule_and_blank_lines(self):
        self.assertEqual(str(offline_html('Vanavond\r\n\r\n<b>20:00</b> Open\n21:00 Live')), 'Vanavond<br><br><b>20:00</b> Open<br>21:00 Live')
        self.assertEqual(str(offline_html('A &amp; B &lt;b&gt;')), 'A &amp; B &lt;b&gt;')

    def test_allowed_format_and_colors(self):
        html=str(offline_html('<strong>Live</strong><hr><i>Straks</i><u>Open</u><span style="color:#ffcc55">Goud</span><font color="red">Rood</font>'))
        self.assertIn('<span style="color:#ffcc55">Goud</span>',html)
        self.assertIn('<span style="color:red">Rood</span>',html)
        self.assertIn('<hr><i>Straks</i><u>Open</u>',html)
        self.assertEqual(str(offline_html('<b><i>x</b>y')), '<b><i>x</i></b>y')

    def test_untrusted_markup_cannot_add_active_elements_or_attributes(self):
        attacks=['<script>alert(1)</script>', '<img src=x onerror=alert(1)>', '<svg><script>alert(1)</script></svg>', '<b onclick="alert(1)" id=x>bold</b>', '<span style="color:red;position:fixed;inset:0" onmouseover="alert(1)">x</span>', '<font color="red;background:url(https://example.com)">x</font>', '<span style="color:expression(alert(1))">x</span>', '<iframe srcdoc="x"></iframe>', '<a href="javascript:alert(1)">x</a>', '<span style="color:red&quot; onclick=&quot;alert(1)">x</span>']
        for attack in attacks:
            with self.subTest(attack=attack):
                tags=Tags();tags.feed(str(offline_html(attack)))
                for tag,attrs in tags.tags:
                    self.assertIn(tag, ('b','strong','i','em','u','p','span','br','hr'))
                    self.assertLessEqual(set(attrs), {'style'})
                    if attrs:self.assertRegex(attrs['style'], r'^color:(?:#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?|[a-zA-Z]{1,20})$')

    def test_same_sanitized_notice_in_page_and_polling(self):
        from test_runtime import RuntimeTests
        case=RuntimeTests();case.setUp();self.addCleanup(case.tearDown)
        text='<b>Vanavond</b>\n\n20:00 Open<hr><span style="color:red">21:00 Live</span>'
        case.event(revision=1,offline_text=text)
        case.post(case.client,'/party/control',action='offline')
        guest=case.app.test_client();expected=str(offline_html(text))
        self.assertIn('<div class="offline-content">'+expected+'</div>',guest.get('/party/').get_data(as_text=True))
        for path in ['/party/state','/party/api/modern','/party/monitor/state']:
            data=guest.get(path).json
            self.assertEqual(data['offlineText'],text)
            self.assertEqual(data['offlineHtml'],expected)
