"""Synthetic scholarly PDFs for layout regression; no real article content."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import pymupdf as pdf

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from starletter import ingest,style

TITLE='古代曆譜與觀測記號辨析'
HEADER='虛構曆學集刊　第 8 卷'
NOTENUM='〔1〕'

def make_paper(n=3):
    with pdf.open() as out:
        note_no=2
        for num in range(1,n+1):
            p=out.new_page(width=596,height=824)
            def text(x,y,s,sz=12,font='china-t'):
                p.insert_text((x,y),s,fontname=font,fontsize=sz)
            text(105,39,HEADER,16)
            text(210,57,'模擬研究科出版部',9)
            text(282,800,'— '+str(num)+' —',10)
            if num==1:
                text(164,117,TITLE,24)
                text(203,153,'作者：虛構研究員',13)
                text(54,191,'摘要：本文是為測試而造的虛構學報版面。',12)
                text(54,211,'關鍵詞：曆法、星圖、抄本',12)
                text(56,251,'一、編校的起點',16)
                text(77,285,'本段有多行很長的正文，用於測試連續的排版規律。我們先談到古代曆譜的記')
                text(56,304,'錄方式，再把假造的欄位與刊印資料分開。正文在換行之後仍應接續到同一段。')
                text(77,338,'另一段用縮排與前面的正文區分，不該與前段併在一起。')
                text(56,362,'加大字的一句仍在正文裡，不是新小節。',14)
                text(56,411,'1.1 紙本與數位稿',14)
                text(77,438,'讀者可以分開檢查原文、日期、書名和圖表。')
                text(92,470,'這是引用塊內的兩句示範，請做清楚的排版。',10.5)
                text(92,487,'引用在下一行接續，並不應當拆成兩個區塊。',10.5)
                p.draw_line((54,704),(193,704),width=.6)
                text(56,725,NOTENUM+' 原樣例的第一條腳注明。',9)
                text(66,739,'同一條腳注還能接續到下一行。',9)
            elif num==3:
                text(54,107,'三、雙欄資料頁',16)
                for col,x in (('左',54),('右',322)):
                    for row in range(7):
                        text(x,145+18*row,col+f'欄第{row+1}行有虛構日表與題記。',12)
                text(54,332,'本頁兩欄讀完後才讀這句貫穿全寬的總結。全寬總結對考證尤其重要，用於對照。',13)
            else:
                text(54,101,'二、曆日和抄本資料',16)
                text(75,129,'中段示範可以保留表格圖像，但不把表格的格子誤作散落段落。')
                if num==2 or 4<=num<=13:
                    text(60,201,'表 '+str(num)+'：虛構校勘矩陣')
                    # Classical three-line table (no vertical rules) on even pages;
                    # full grid on odd pages.
                    x0,y0=61,225
                    for k in ((0,1,4) if num%2==0 else range(5)):
                        p.draw_line((x0,y0+k*24),(x0+426,y0+k*24),width=.7)
                    if num%2: 
                        for k in range(4):p.draw_line((x0+k*142,y0),(x0+k*142,y0+96),width=.7)
                    for row in range(4):
                        for col in range(3):
                            text(x0+12+col*142,y0+17+row*24,'格值'+str(num)+str(row)+str(col),11)
                    text(60,342,'表注：格值全是虛構，便於比對裁圖。',10)
                text(74,400,'本頁末句仍是正文字，不因表格或頁面順序而失去對應。')
                if num==2:
                    p.draw_line((54,705),(193,705),width=.6)
                    text(56,728,'〔2〕 本文第二條虛構腳注。',9)
            if n>=37 and num>=3:
                p.draw_line((54,704),(193,704),width=.6)
                note_no+=1;text(56,725,f'〔{note_no}〕 合成腳注便於驗證全文完整。',9)
                if num<=13:
                    note_no+=1;text(56,743,f'〔{note_no}〕 合成腳注補充說明，保留原來編號。',9)
        return out.tobytes(garbage=4,deflate=True)
    
class PaperLayout(unittest.TestCase):
    def test_title_continuations_and_footnotes(self):
        a=ingest.from_bytes('合成曆學論文.pdf',make_paper())
        self.assertEqual(a['title'],TITLE)
        self.assertNotIn(HEADER,a['body'])
        self.assertIn('曆譜的記錄方式',a['body'])
        self.assertNotIn('## 加大字的一句',a['body'])
        self.assertIn('一、編校的起點',a['body'])
        self.assertIn('> 這是引用塊內的兩句示範',a['body'])
        self.assertIn('1.1 紙本與數位稿',a['body'])
        self.assertGreater(a['body'].index(NOTENUM),a['body'].index('雙欄資料頁'))
        self.assertIn('同一條腳注還能接續',a['body'])
        self.assertEqual(a['body'].count(NOTENUM),1)
    
    def test_two_columns_keep_reading_order(self):
        a=ingest.from_bytes('合成曆學論文.pdf',make_paper())
        b=a['body']
        self.assertLess(b.index('左欄第7行'), b.index('右欄第1行'))
        self.assertLess(b.index('右欄第7行'), b.index('貫穿全寬'))

    def test_many_tables_cropped_and_exported(self):
        a=ingest.from_bytes('合成37頁.pdf',make_paper(37))
        self.assertEqual(len(a['assets']),11)
        for i in range(1,49):self.assertEqual(a['body'].count(f'〔{i}〕'),1)
        self.assertTrue(any('48 条页脚注' in warning for warning in a['warnings']))
        self.assertIn('表注：格值全是虛構',a['body'])
        self.assertIn('虛構校勘矩陣',a['body'])
        self.assertEqual(a['body'].count('二、曆日和抄本資料'),1)
        all_files=list(style.files_for(a,style.theme('orbit')))
        images=[name for name,data in all_files if name.startswith('images/')]
        self.assertEqual(len(images),11)
        self.assertNotIn('格值210',a['body']) # table text appears only in the crop
        self.assertIn('<img ',all_files[0][1].decode())
        self.assertIn('<h3 ',all_files[0][1].decode())

if __name__=='__main__':unittest.main()
