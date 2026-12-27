"""Offline comparison: full OCR vs conservative ROI on an MP4 sample.

Optional OpenCV dependency, included in requirements_video.txt. Does not
establish exact recall (no manually annotated ground truth).
"""
import sys
import cv2
from PIL import Image
from engine import PartyConfig, parse_line
from ocr_source import OCRReader, PROFILES
from reconciler import Reconciler


def replay(video, duration=12, step=0.5):
    frames=[]
    cap=cv2.VideoCapture(video)
    if not cap.isOpened(): raise FileNotFoundError(video)
    for index in range(int(duration/step)):
        seconds = index*step
        cap.set(cv2.CAP_PROP_POS_MSEC,seconds*1000)
        ok, img=cap.read()
        if not ok: break
        frames.append((seconds,Image.fromarray(cv2.cvtColor(img,cv2.COLOR_BGR2RGB))))
    cap.release()
    config=PartyConfig('You',['Skelo','Vanna'],{'Ropoptil':'Skelo'})
    for incremental in (False,True):
        reader=OCRReader(profile=PROFILES[1],detect_unchanged=False,incremental=incremental)
        recon=Reconciler()
        ms=[];events=[];roi=0;uncertain=0
        for seconds,img in frames:
            scan=reader.scan(img)
            if scan.is_delta:
                lines,status=recon.feed_delta(scan.lines or [],scan.scroll_px);roi+=1
            else:
                lines,status=recon.feed(scan.lines or [])
            if status.startswith('uncertain'):
                uncertain+=1
            events.extend(e for line in lines for e in parse_line(line,config,seconds))
            ms.append(scan.tesseract_ms)
        print(('Incremental' if incremental else 'Full'),
              'frames=',len(frames), 'roi=',roi,'accepted=',len(events),
              'damage=',sum(e.amount for e in events if e.kind=='damage'),
              'uncertain=',uncertain,'avg_ocr_ms=',round(sum(ms)/len(ms)))


if __name__=='__main__':
    replay(sys.argv[1] if len(sys.argv)>1 else '../group(1).mp4')
