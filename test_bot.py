import unittest,os
from unittest.mock import patch
import bot as b
from datetime import date
class Test(unittest.TestCase):
    def setUp(self):
        b.init(':memory:')
        b.admins=[1]
        b.channel='@test'
        self.t=b.now().date()
        self.q='Минск Арена Концерт Лето '+b.fmt(self.t)+' вход свободный'
        self.p=b.Pages()
        self.p['0']=self.q
        self.p.urls['0']='https://kvitki.by/test'
        self.x=dict(id=0,title='Лето',place='Арена',quote=self.q,start=str(self.t),note='Живая музыка')
    def tearDown(self):
        b.db.close()
    def test_calendar(self):
        d=date(2026,12,31)
        self.assertEqual(b.period(0,7,d),(date(2027,1,1),date(2027,1,31)))
        self.assertEqual(b.period(0,5,date(2027,1,3)),(date(2027,1,3),)*2)
        self.assertEqual(b.period(7,2,d)[0],date(2026,12,29))
        self.assertEqual(b.period(2,6,date(2028,2,4))[1].day,29)
    def test_filter(self):
        def check(**kw): return b.validate(self.x|kw,self.p,6,self.t,self.t,b.now())
        self.assertTrue(check())
        for obj in [dict(title='Выдумка'),dict(start=str(self.t+b.D)),dict(quote=self.q+' бонус'),dict(time='00:00')]:
            self.assertFalse(check(**obj))
    @patch.dict(os.environ,DEEPSEEK_API_KEY='x')
    @patch('sources.collect')
    @patch('bot.api')
    def test_search(self,m,collect):
        import tempfile
        self.x['c']=0
        row=dict(url=self.p.urls['0'],text=self.q,photo='https://kvitki.by/photo.jpg',kind='events')
        collect.return_value=[('www.kvitki.by',[row],'ok')]
        m.return_value=dict(choices=[dict(message=dict(content=b.json.dumps(dict(items=[self.x,self.x]))))])
        with tempfile.TemporaryDirectory() as folder:
            b.db.close()
            b.init(folder+'/test.db')
            b.refresh()
            b.refresh()
            m.assert_called_once()
            self.assertEqual(len(b.search(0,self.t,self.t)[0]),1)
            self.assertEqual(len(b.search(6,self.t,self.t)[0]),1)
            self.assertFalse(b.search(1,self.t,self.t)[0])
            self.assertFalse(b.search(0,self.t+b.D,self.t+b.D)[0])
            b.db.execute('update catalog set checked=0')
            self.assertFalse(b.search(0,self.t,self.t)[0])
    def test_html(self):
        import sources as s
        h='minsknews.by'
        doc=s.Document('<a href="/vystavka-minsk/">Выставка</a><a href="https://invalid.com">Музей</a>')
        self.assertEqual(s.candidates(doc,'https://'+h,h),['https://minsknews.by/vystavka-minsk/'])
        raw='<meta property="og:image" content="/a.jpg"><script type="application/ld+json">{"startDate":"2027-01-03"}</script><h1>Минск</h1>'
        rec=s.Document(raw).record('https://'+h,'news')
        self.assertIn('2027-01-03',rec['text'])
        self.assertEqual(rec['photo'],'https://minsknews.by/a.jpg')
    @patch('bot.tg',return_value={'message_id':9})
    def test_photo(self,m):
        from concurrent.futures import Future
        f=Future()
        y=b.validate(self.x,self.p,0,self.t,self.t,b.now())
        y['photo']='https://kvitki.by/photo.jpg'
        f.set_result(([y],1,1))
        b.finish((1,0,self.t,self.t,0),f)
        for s in ['one 1 0','cover 1','publish 1 2']: b.handle(1,s)
        self.assertEqual(sum(call.args[0]=='sendPhoto' for call in m.call_args_list),2)
    @patch('bot.tg',return_value={'message_id':4})
    def test_flow(self,m):
        from concurrent.futures import Future
        f=Future()
        y=b.validate(self.x,self.p,0,self.t,self.t,b.now())
        f.set_result(([y],1,1))
        b.finish((1,0,self.t,self.t,0),f)
        for s in ['toggle 1 0','preview 1','ask 1 1','edit 1']: b.handle(1,s)
        b.message(1,'Текст & ссылка')
        with self.assertRaises(ValueError): b.publish(1,1,1)
        with self.assertRaises(ValueError): b.publish(2,1,2)
        b.publish(1,1,2)
        with self.assertRaises(ValueError): b.publish(1,1,2)
        self.assertTrue(b.seen(y))
        self.assertEqual(sum(call.kwargs.get('chat_id')=='@test' for call in m.call_args_list),1)
    @patch('bot.launch')
    def test_timer(self,m):
        b.db.execute("update rules set mode=1,day=7,hour=? where id=1",(b.now().strftime('%H:%M'),))
        b.tick()
        b.tick()
        m.assert_called_once()
if __name__=='__main__': unittest.main()
