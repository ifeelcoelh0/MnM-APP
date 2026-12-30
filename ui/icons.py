"""Small pictures, 16 x 16, drawn for this app: one per class, pets and the kinds of effect.

They stand beside a name, never instead of one. Each letter is a colour; a
drawing 8 wide is the left half of a symmetrical one.
"""
from __future__ import annotations

from PIL import Image, ImageTk

from . import theme as t

COLORS = {'W': '#F2ECFF', 'S': '#C3BBD8', 's': '#7D7399', 'D': '#1B1430', 'G': '#F0C75E', 'g': '#B07F33',
          'R': '#E8456B', 'r': '#8E2246', 'P': '#B79BFF', 'p': '#6F51B5', 'B': '#7CC4FF', 'b': '#3F6FC4',
          'E': '#7BD88F', 'e': '#3B8A57', 'N': '#B87C4A', 'n': '#74492C', 'O': '#FF9A4D', 'Y': '#FFF3CF'}
ART = {
    'Archer': '''
.....NN.........
....SNNNN.......
....S..NNN......
....S....NN.....
....S.....NN....
....S......N....
RR..S......NN...
.RR.S......NNWW.
sSSSSSSSSSSSSWWW
.RR.S......NNWW.
RR..S......NN...
....S......N....
....S.....NN....
....S....nN.....
....S..nnN......
....Snnnn.......''',
    'Bard': '''
............nN..
...........nNG.N
............NN..
...........YnNG.
..........Yn.N..
.........Yn.....
...OOO..Yn......
..OONNOYnOO.....
.OONNNYnNNOO....
.ONNNDDYNNNO....
.ONNNDDNNNNO....
.ONNYNNNNNNO....
.OONNYNNNNOO....
..ONNNNNNNO.....
...OONNNOO......
.....OOO........''',
    'Beastmaster': '''
.s......
.ss.....
.sSs....
.sSSs...
.sSSSsss
.sSSSSSS
.SSSSSSS
.SSGGSSS
.SSGDSSS
sSSSSSSW
.sSSSSWW
..sSSWWW
....sWWD
.....WWD
.....sWW
......sW''',
    'Cleric': '''
.......Y
.......Y
.Y....GG
..Y...GY
......GY
......GY
..GGGGGY
YYGYYYYY
YYGYYYYY
..ggggGY
......GY
......GY
..Y...GY
.Y....gg
.......Y
.......Y''',
    'Druid': '''
.......E
......EE
.....EEe
....EEEe
...EEEEe
...EeEEe
..EEEeEe
..EEEEee
..EeEEEe
..EEeEEe
..eEEeEe
...eEEee
....eeee
......en
.......n
.......n''',
    'Elementalist': '''
.......O........
......OO........
......OOB.......
.....OOOBB......
.O...OOOBB......
.OO.OOGOBBB..B..
.OO.OGGOBBB.BB..
OOOOOGGOBWBBBB..
OOGOGGGOBWWBBBB.
OGGGGYGOBYWWBBB.
OGGYGYYOBYYWWBB.
OGGYYYYOBYYYWBB.
OOGGYYYOBYYWWBB.
.OOGGYYOBYWWBB..
..OOGGGOBWWBB...
....OOOOBBB.....''',
    'Enchanter': '''
........
.......P
.P.....P
..P.....
......PP
....PPWW
..PPWWWp
.PWWWppP
PWWWWpPD
PWWWWpPD
.PWWWppP
..PPWWWp
....PPWW
..P...PP
.P.....P
.......P''',
    'Fighter': '''
......rR
.....rRR
.....rRR
....SSSS
...SWSSS
..SWSSSS
..SWSSSS
..SSSSSS
..SDDDDS
..SSDDDS
..sSSSDS
..sSSSDS
..sSSSDS
...sSSDS
....ssDs
........''',
    'Inquisitor': '''
................
..rRRRRRRRRRRr..
.rRRRRRRRRRRRr..
.rRGGRRRRRGGRr..
.rRGRRRGRRRGRr..
.rRRRRRGRRRRRr..
.rRRRGGGGGRRRr..
.rRRRRRGRRRRRr..
.rRRRRRGRRRRRr..
.rRGRRRGRRRGRr..
.rRGGRRRRRGGRr..
.rRRRRRRRRRRRr..
.rSWWWWWWWWWWr..
.rWSSSSSSSSSSr..
..rrrrrrrrrrrr..
................''',
    'Monk': '''
................
...OOO..........
..OYYYOOOO......
..OYOYYOYYOO....
..OYOYYOYYOYO...
..OYOYYOYYOYO...
.OOOOYYOYYOYO...
OYYYOOOOOOOYO...
OYYYYYYYOYYYO...
.OYYYYYYOYYYO...
..OYYYYYYYYO....
...OYYYYYYYO....
...RRRRRRRRR....
...RrRRRrRRR..R.
...RRRRRRRRRRR..
............RR..''',
    'Necromancer': '''
........
....SWWW
...SWWWW
..SWWWWW
..SWWWWW
..SWWWWW
..SDDDWW
..SDEDWW
..SDDDWW
...SWWWD
....SWWD
....SWWW
....SDWD
....SDWD
.....SsS
........''',
    'Paladin': '''
........
.SS..SSS
.SbSSbbb
.SBbbbbG
.SBbbbbG
.SBbbbbG
.SBbGGGG
.SBbGGGG
.sBbbbbG
.sbbbbbG
..sbbbbG
..sbbbbG
...sbbbb
....sbbb
.....ssb
.......s''',
    'Ranger': '''
.R..E..R..E.....
.RR.EE.RR.EE....
.RR.EE.RR.EE....
..S..S..S..S....
..S..S..S..S....
.nGGGGGGGGGGn...
..NNNNNNNNNNn...
..NNNENNNNNNn...
..NNEENNNNNn....
..NNEEENNNNn....
...NNEENNNNn....
...NNNENNNNn....
...gGGGGGGg.....
....NNNNNNn.....
....nNNNNn......
.....nnnn.......''',
    'Rogue': '''
......gG
......GY
.......n
......nN
......nN
...G..nN
...GGGGG
....gggg
.....sSW
.....sSW
.....sSW
.....sSW
......eE
......eE
.......E
.......E''',
    'Shadow Knight': '''
.......pp.......
......pRRp......
......pRRp......
......pRRp......
......pRRp......
...p..pRRp..p...
......pRRp......
.p....pRRp....p.
......pRRp......
..P...pRRp...P..
..PPPPPPPPPPPP..
...pp..SS..pp...
.......ss.......
.......SS.......
......sWWs......
.......ss.......''',
    'Shaman': '''
..E.....
..EE....
R..Ennnn
RR.nNNNN
.RRNNNNN
..rNGGNN
...NGDNN
...NGGNN
...NNNNn
...NNNNn
...NRRNN
...NWDWD
...NDWDW
...nNRRR
....nNNN
.....nnn''',
    'Spellblade': '''
.............BWW
....B.......BWWB
...BB......BWWB.
..BBB.....BWWB..
...BB....BWWB...
..BB....BWWB....
.......BWWB..B..
..G...BWWB..BB..
..GG.BWWB..BBB..
...GGWWB....BB..
....GGB....BB...
...NNGG....B....
..NN..GG........
.NN.............
GG..............
GG..............''',
    'Wizard': '''
........
.......P
......pP
......pP
.....pPP
.....pPG
....ppPP
....pPPP
....pGPP
...ppPPP
...ggGGG
..pppPPP
ppppPPPP
.pppppPP
...ppppp
........''',
    'pet': '''
................
.....SS..SS.....
....SWWSSWWS....
....SWWSSWWS....
.SS.SWWSSWWS.SS.
SWWS.SS..SS.SWWS
SWWS........SWWS
SWWS..SSSS..SWWS
.SS..SWWWWS..SS.
....SWWWWWWS....
...SWWWWWWWWS...
...SWWWWWWWWS...
...SWWWWWWWWS...
...SWWSSSSWWS...
....SS....SS....
................''',
    'mez': '''
.....YYY........
...YYG....PPPPP.
..YYG........P..
..YG........P...
.YYG.......P....
.YYG......PPPPP.
.YYG............
.YYG...PPPP.....
.YYYG....P......
.YYYG...P.......
..YYYG.PPPP...G.
..YYYYGG....GGY.
...YYYYYGGGGYY..
....YYYYYYYYY...
......YYYYY.....
................''',
    'weaken': '''
................
.PPP..PPP..PPPP.
.PpppPpp..PpppP.
.Ppppppp..PpppP.
.Pppppp..PppppP.
.Ppppppp..PpppP.
.Pppppppp..PppP.
.Ppppppp..PpppP.
.Pppppp..PppppP.
..Ppppp..Ppppp..
..Pppppp..Pppp..
...Pppppp..Pp...
...Ppppp..Ppp...
....Pppp..PP....
.....PP..PP.....
.......P........''',
    'dot': '''
.......E
.......E
......EE
......EE
.....EEE
.....EEE
....EEEE
....EEEE
...EEEEE
...EYEEE
...EYEEE
...EYYEE
...eEEEE
....eEEE
.....eee
........''',
    'slow': '''
........
..GGGGGG
..gggggg
...SDDDD
...SDDDD
...SYYYY
....SYYY
.....SYY
......SY
.....SDY
....SDDY
...SDDYY
...SDYYY
..gggggg
..GGGGGG
........''',
    'root': '''
..E.....
..EE..NN
...Ee.NN
.....eNN
......NN
...EEeNN
..EE..eN
.......e
......Nn
.....NNN
...NNNnN
.NNNn.NN
NNn..NNN
n...NNnN
...NNn.N
...n...n''',
    'stun': '''
................
......GG........
......GG........
...GGGYYGGG.....
....GGYYGG......
.....GGGG.......
....GG..GG..Y...
....G....G.YYY..
............Y...
.Y..............
YYY.......GG....
.Y......GGYYGG..
....Y....GGGG...
...YYY...G..G...
....Y...........
................''',
    'fear': '''
........
.....WWW
...WWWWW
..WWWWWW
..WWWWWW
.WWWDDWW
.WWWDDWW
.WWWDDWW
.WWWWWWW
.WWWWWWD
.WWWWWWD
.WWWWWWW
.SWWWWWW
.SWWWWWW
.SS.SWW.
.S...S..''',
    'charm': '''
........
..RRRR..
.RRRRRR.
RRYYRRRR
RRYRRRRR
RRYRRRRR
RRRRRRRR
RRRRRRRR
.RRRRRRR
.rRRRRRR
..rRRRRR
...rRRRR
....rRRR
.....rRR
......rR
.......r''',
    'buff': '''
........
.......E
......EE
.....EEE
....EEEE
...EEEEE
..EEEEEE
.eeeEEEE
....EEEE
....EEEE
....EEEE
........
....EEEE
....eeee
........
........''',
}
KINDS = {'mez': 'mez', 'debuff': 'weaken', 'dot': 'dot', 'slow': 'slow', 'snare': 'slow', 'root': 'root', 'stun': 'stun',
         'fear': 'fear', 'charm': 'charm', 'buff': 'buff'}  # category of an ability: its picture
_images = {}


def draw(name: str, times: int = 1) -> Image.Image:
    rows = [row if len(row) == 16 else row + row[::-1] for row in ART[name].split()]
    image = Image.new('RGBA', (16, 16))
    for y, row in enumerate(rows):
        for x, letter in enumerate(row):
            if letter != '.':
                image.putpixel((x, y), (*bytes.fromhex(COLORS[letter][1:]), 255))
    return image.resize((16 * times, 16 * times), Image.Resampling.NEAREST)


def icon(master, name: str, pixel=2.0, factor=1.0) -> ImageTk.PhotoImage:
    """`pixel`: the size of each pixel of the drawing, in design pixels. Always whole on the screen."""
    times = max(1, t.px(pixel * factor))
    key = str(master.winfo_toplevel().tk), name, times
    if key not in _images:
        _images[key] = ImageTk.PhotoImage(draw(name, times), master=master)
    return _images[key]


def forget():
    """Images belong to a Tk instance."""
    _images.clear()
