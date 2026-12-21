"""بوابة أنظمة العمل (الصفحة الرئيسية /):  python manage.py test award.test_systems_portal"""
import re
from unittest import mock

from django.test import TestCase

from award import systems_portal as sp

URLS = ['https://1.iajaward.org', 'https://2.iajaward.org', 'https://3.iajaward.org', 'https://4.iajaward.org',
        'https://5.iajaward.org', 'https://6.iajaward.org', 'https://8.iajaward.org', 'https://9.iajaward.org']
# كلمات تقنية لا يجوز أن تظهر للزائر
TECH = re.compile(r'\b(Flask|Django|Python|SQLite|PostgreSQL|API|server|database|port|JavaScript)\b|'
                  r'خادم|قاعدة البيانات|برمجة|برمجي|منفذ', re.I)


class SystemsPortalTest(TestCase):
    def setUp(self):
        sp._cache.update(at=0.0, data=None)

    def _visible_text(self, html):
        html = re.sub(r'<(script|style)\b.*?</\1>', ' ', html, flags=re.S)
        return re.sub(r'<[^>]+>', ' ', html)

    def test_arabic_page(self):
        r = self.client.get('/systems/')
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn('lang="ar" dir="rtl"', html)
        self.assertIn('بوابة أنظمة العمل', html)
        for u in URLS:
            self.assertIn(f'href="{u}"', html)
        self.assertEqual(html.count('<dialog class="sys"'), 8)
        self.assertIn('Trolley Reservation', html)
        self.assertNotRegex(self._visible_text(html), TECH)
        self.assertNotRegex(html, r'عربة|عربات|حواسيب')
        self.assertIn('award/portal-icon.svg', html)   # أيقونة البوابة نفسها لا أيقونة الجائزة

    def test_english_page_and_cookie(self):
        r = self.client.get('/systems/?lang=en')
        html = r.content.decode()
        self.assertIn('lang="en" dir="ltr"', html)
        self.assertIn('Work Systems Portal', html)
        self.assertNotRegex(self._visible_text(html), TECH)
        self.assertEqual(r.cookies[sp.LANG_COOKIE].value, 'en')
        # اللغة المحفوظة تبقى عند العودة دون ?lang
        self.assertIn('lang="en" dir="ltr"', self.client.get('/systems/').content.decode())

    def test_unknown_lang_falls_back_to_arabic(self):
        self.assertIn('lang="ar" dir="rtl"', self.client.get('/systems/?lang=xx').content.decode())

    def test_ticker_proxies_venues_and_sanitizes(self):
        payload = {'enabled': True, 'html': '<p>خبر <b>مهم</b><script>alert(1)</script></p>'
                   '<p onclick="x()"><a href="javascript:alert(1)">رابط</a></p>',
                   'htmlEn': '<p>News</p>', 'rssItems': [{'title': 'T', 'link': 'javascript:x'}],
                   'speedSeconds': 30, 'bgColor': 'red;x', 'textColor': '#ffffff', 'secret': 'no'}
        resp = mock.Mock(status_code=200, json=mock.Mock(return_value=payload))
        with mock.patch.object(sp.requests, 'get', return_value=resp):
            d = self.client.get('/systems/ticker.json').json()
        self.assertTrue(d['enabled'])
        self.assertNotIn('script', d['html'])
        self.assertNotIn('onclick', d['html'])
        self.assertNotIn('javascript', d['html'])
        self.assertIn('<b>مهم</b>', d['html'])
        self.assertEqual(d['rssItems'][0]['link'], '')
        self.assertEqual(d['bgColor'], '')
        self.assertNotIn('secret', d)

    def test_ticker_hidden_when_venues_unreachable(self):
        with mock.patch.object(sp.requests, 'get', side_effect=OSError):
            self.assertEqual(self.client.get('/systems/ticker.json').json(), {'enabled': False})

    def test_award_site_moved_and_links_back(self):
        r = self.client.get('/')
        self.assertEqual(r.status_code, 200)
        self.assertIn('href="/systems/"', r.content.decode())    # رابط البوابة في تذييل موقع الجائزة
        self.assertIn('href="/"', self.client.get('/systems/').content.decode())   # ورابط الجائزة أسفل البوابة

    def test_old_address_redirects(self):
        r = self.client.get('/award/')
        self.assertEqual((r.status_code, r['Location']), (301, '/'))

    def test_settings_from_admin(self):
        from award.models import WorkPortalSetting, WorkPortalSystem
        self.assertEqual(WorkPortalSystem.objects.count(), 8)
        WorkPortalSystem.objects.filter(url='https://5.iajaward.org').update(is_active=False)
        WorkPortalSetting.objects.update(title_ar='أنظمتنا', hint_ar='', show_award_link=False, show_ticker=False)
        html = self.client.get('/systems/').content.decode()
        self.assertIn('أنظمتنا', html)
        self.assertNotIn('https://5.iajaward.org', html)
        self.assertEqual(html.count('<dialog class="sys"'), 7)
        self.assertNotIn('class="hint"', html)
        self.assertNotIn('href="/"', html.split('<main')[-1])
        with mock.patch.object(sp.requests, 'get') as g:
            self.assertEqual(self.client.get('/systems/ticker.json').json(), {'enabled': False})
            g.assert_not_called()

    def test_admin_pages(self):
        from django.contrib.auth.models import User
        User.objects.create_superuser('root', 'r@x.test', 'Pass-12345-x')
        self.client.force_login(User.objects.get(username='root'))
        self.assertEqual(self.client.get('/admin/').status_code, 200)
        self.assertEqual(self.client.get('/admin/award/workportalsystem/').status_code, 404)
        self.assertNotIn('workportal', self.client.get('/admin/').content.decode())

    def test_editor_does_not_see_portal_links(self):
        from django.contrib.auth.models import User
        u = User.objects.create_user('ed', 'e@x.test', 'Pass-12345-x', is_staff=True)
        self.client.force_login(u)
        html = self.client.get('/admin/').content.decode()
        self.assertNotIn('/systems/', html)
        self.assertNotIn('workportal', html)

    def test_add_judge_page(self):
        from django.contrib.auth.models import User
        from award.models import Profile, JudgingCommittee
        self.client.force_login(User.objects.create_superuser('root3', 'r3@x.test', 'Pass-12345-x'))
        c = JudgingCommittee.objects.create(name='لجنة العلوم')
        self.assertEqual(self.client.get('/admin/add-judge/').status_code, 200)
        r = self.client.post('/admin/add-judge/', {'name': 'سامي', 'email': 'J@X.test', 'committees': [c.pk]})
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(email='j@x.test')
        self.assertEqual(u.profile.role, 'judge')
        self.assertIn(u, c.members.all())
        r = self.client.post('/admin/add-judge/', {'name': 'مكرر', 'email': 'j@x.test'})
        self.assertEqual(r.status_code, 200)
        ed = User.objects.create_user('ed2', 'e2@x.test', 'Pass-12345-x', is_staff=True)
        self.client.force_login(ed)
        self.assertEqual(self.client.get('/admin/add-judge/').status_code, 403)

    def test_add_user_page_creates_editor_without_portal(self):
        from django.contrib.auth.models import User
        self.client.force_login(User.objects.create_superuser('root4', 'r4@x.test', 'Pass-12345-x'))
        self.assertEqual(self.client.get('/admin/add-user/').status_code, 200)
        r = self.client.post('/admin/add-user/', {'name': 'منى', 'email': 'M@x.test', 'role': 'editor'})
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(email='m@x.test')
        self.assertTrue(u.is_staff and not u.is_superuser)
        self.assertTrue(u.has_perm('award.change_news'))
        self.assertFalse(u.has_perm('award.change_workportalsystem'))
        self.client.force_login(u)
        self.assertEqual(self.client.get('/admin/add-user/').status_code, 403)

    def test_default_user_add_redirects_to_simple_page(self):
        from django.contrib.auth.models import User
        self.client.force_login(User.objects.create_superuser('root5', 'r5@x.test', 'Pass-12345-x'))
        r = self.client.get('/admin/auth/user/add/')
        self.assertEqual((r.status_code, r['Location']), (302, '/admin/add-user/'))

    def test_hero_slides_page(self):
        import tempfile
        from django.contrib.auth.models import User
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from award.models import HeroSlide, SiteSetting
        self.client.force_login(User.objects.create_superuser('root6', 'r6@x.test', 'Pass-12345-x'))
        st = SiteSetting.objects.first() or SiteSetting.objects.create()
        st.hero_side_video_url = 'https://www.youtube.com/watch?v=old12345678'
        st.save()
        self.assertEqual(self.client.get('/admin/hero-slides/').status_code, 200)
        self.assertEqual(self.client.get('/admin/hero-video/').status_code, 302)          # الصفحة القديمة تحوّل إلى الجديدة
        png = (b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89'
               b'\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7V\x8f]\x00\x00\x00\x00IEND\xaeB`\x82')
        with tempfile.TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            r = self.client.post('/admin/hero-slides/', {'action': 'add', 'file': SimpleUploadedFile('a.png', png, 'image/png')})
            self.assertEqual(r.status_code, 302)
            kinds = [x.kind for x in HeroSlide.objects.order_by('order')]
            self.assertEqual(kinds, ['youtube', 'image'])       # الفيديو القديم صار الشريحة الأولى ولم يختفِ
            self.assertEqual(self.client.post('/admin/hero-slides/', {'action': 'add', 'youtube': 'not a link'}).status_code, 302)
            self.assertEqual(HeroSlide.objects.count(), 2)
            img = HeroSlide.objects.get(media_type='image')
            self.client.post('/admin/hero-slides/', {'action': 'up', 'id': img.pk})
            self.assertEqual([x.kind for x in HeroSlide.objects.order_by('order')], ['image', 'youtube'])
            self.client.post('/admin/hero-slides/', {'action': 'toggle', 'id': img.pk})
            img.refresh_from_db()
            self.assertFalse(img.is_active)
            self.client.post('/admin/hero-slides/', {'action': 'seconds', 'seconds': '9'})
            self.assertEqual(SiteSetting.objects.first().slide_seconds, 9)
            self.client.post('/admin/hero-slides/', {'action': 'delete', 'id': img.pk})
            self.assertEqual(HeroSlide.objects.count(), 1)

    def test_hero_slides_forbidden_for_plain_staff(self):
        from django.contrib.auth.models import User
        User.objects.create_user('st1', 'st1@x.test', 'Pass-12345-x', is_staff=True)
        self.client.login(username='st1', password='Pass-12345-x')
        self.assertEqual(self.client.get('/admin/hero-slides/').status_code, 403)

    def test_admin_logout_goes_home(self):
        from django.contrib.auth.models import User
        self.client.force_login(User.objects.create_superuser('root2', 'r2@x.test', 'Pass-12345-x'))
        r = self.client.post('/admin/logout/')
        self.assertEqual((r.status_code, r['Location']), (302, '/'))

    def test_why_page(self):
        from award.models import WorkPortalSystem
        r = self.client.get('/why/')
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn('لماذا أنظمة العمل؟', html)
        self.assertEqual(html.count('class="why"'), 8)
        self.assertEqual(html.count('class="why-result"'), 8)
        self.assertIn('النتيجة: أعطال تُحَلّ أسرع', html)
        for u in URLS:
            self.assertIn(f'href="{u}"', html)
        self.assertNotRegex(self._visible_text(html), TECH)
        en = self.client.get('/why/?lang=en').content.decode()
        self.assertIn('lang="en" dir="ltr"', en)
        self.assertIn('Result: faults are fixed faster', en)
        self.assertNotRegex(self._visible_text(en), TECH)
        # التعديل من لوحة التحكم يظهر، والفارغ يرجع إلى السطر التعريفي وآلية العمل
        WorkPortalSystem.objects.filter(url='https://5.iajaward.org').update(
            why_title_ar='', why_points_ar='', why_result_ar='')
        html = self.client.get('/why/?lang=ar').content.decode()
        self.assertEqual(html.count('class="why-result"'), 7)
        self.assertIn('إدارة مواعيد الجرس المدرسي من مكان واحد', html)
        # روابط بين الصفحتين
        self.assertIn('href="/why/"', self.client.get('/systems/').content.decode())
        self.assertIn('href="/"', html)

    def test_admin_named_for_the_whole_site(self):
        self.client.logout()
        html = self.client.get('/admin/login/').content.decode()
        self.assertIn('لوحة تحكم الموقع الرئيسي', html)
        self.assertNotIn('لوحة تحكم جائزة', html)
        self.assertIn('award/portal-icon.svg', html)
