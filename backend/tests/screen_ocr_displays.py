from PIL import Image,ImageDraw,ImageFont
"""Windows OCR integration using two generated screens and an isolated archive."""
import time,tempfile
from syfu import screen_context as sc
from unittest.mock import patch
from syfu.screen_archive import Archive
from pathlib import Path
from threading import Thread
from syfu.screen_ocr import interface

# A chat that discusses the timeline is still a chat, even with copied UI labels.
chat = interface(["Codex New chat Recents Screenshot timeline Search screenshots Show on timeline OCR"])
assert "Codex conversation" in chat and "timeline" in chat
assert "layout" in interface(["SYFU Settings General Appearance Screen privacy Backup Compact Preferences"])
assert "Browsing" in interface(["SYFU Screenshot timeline Private archive Show on timeline"])
assert "YouTube" in interface(["YouTube Subscribe Share Comments Video"])

def fixture(lines):
    im=Image.new("RGB",(1920,1080),"#131313")
    draw=ImageDraw.Draw(im)
    font=ImageFont.truetype("C:/Windows/Fonts/arial.ttf",32)
    for i,line in enumerate(lines):
        draw.text((90,70+95*i),line,font=font,fill="white")
    return im
with tempfile.TemporaryDirectory() as tmp:
    a=Archive(Path(tmp)/'archive')
    try:
        with patch.object(Thread,'start'): proc=sc.Processor(a)
        for d,lines in [('DISPLAY1',['Codex','New chat','Scheduled screenshots','Automatic screenshots every five minutes']),('DISPLAY5',['YouTube','You have been suspended','Restart game','Subscribe','Share','Comments','301 views'])]:
            key=a.save(fixture(lines),d,'fixture',lambda:True,'manual-batch-x')
            if d=='DISPLAY5':
                with a.transaction() as db:
                    db.execute("insert into summaries values(?,?)",(key,'Visible content: screen capture settings.'))
                    db.execute("update processing set state='done' where capture=?",(key,))
                    db.execute("insert into analysis_versions values(?,2)",(key,))
        proc.control('start')
        with patch.object(sc,'classify',return_value=None):
            for _ in range(2):
                job=a.claim_work(time.time())
                assert job
                proc.process(*job,proc.generation)
        items={g['display']:g['summary'] for g in sc.grouped(a.db)}
        print(items)
        assert 'YouTube' in items['Display 5'] and 'suspension' in items['Display 5']
        assert 'Codex' in items['Display 1']
        assert len(a.db.execute('select * from summaries').fetchall())==2
        a.requeue_unclear()
        assert not a.claim_work(time.time())
    finally:
        a.db.close()
        a.writer.close()
