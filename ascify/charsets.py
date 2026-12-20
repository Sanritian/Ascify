"""Character pools per language.

Each pool is a *seed*: the engine measures how much ink every character
actually puts on the page (rendered in the target font) and then picks a
ramp that is evenly spaced in density. That is why a pool only needs to
contain a good spread of characters - it does not need to be ordered.

The first character of every pool should be the lightest one available for
that script, because it is what empty / blown-out areas fall back to.
"""

from __future__ import annotations

# mode -> how many distinct characters end up in the ramp
MODES = {"simple": 10, "complex": 70}

# family decides glyph metrics (cell aspect ratio) and which font is loaded
LANGUAGES = {
    "english": {"label": "英语", "family": "latin", "sample": "A"},
    "german": {"label": "德语", "family": "latin", "sample": "A"},
    "french": {"label": "法语", "family": "latin", "sample": "A"},
    "spanish": {"label": "西班牙语", "family": "latin", "sample": "A"},
    "italian": {"label": "意大利语", "family": "latin", "sample": "A"},
    "portuguese": {"label": "葡萄牙语", "family": "latin", "sample": "A"},
    "polish": {"label": "波兰语", "family": "latin", "sample": "A"},
    "russian": {"label": "俄语", "family": "latin", "sample": "Ш"},
    "chinese": {"label": "中文", "family": "cjk", "sample": "制"},
    "japanese": {"label": "日语", "family": "cjk", "sample": "あ"},
    "korean": {"label": "韩语", "family": "cjk", "sample": "한"},
}

DEFAULT_LANGUAGE = "english"

POOLS = {
    "english": (
        " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
    ),
    "german": (
        " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
        "ÄÖÜäöüß"
    ),
    "french": (
        " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
        "ÉÈÊËÀÂÇÎÏÔÙÛÜéèêëàâçîïôùûü"
    ),
    "spanish": (
        " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
        "ÁÉÍÓÚÜÑáéíóúüñ"
    ),
    "italian": (
        " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
        "ÀÈÉÌÍÒÓÙÚàèéìíòóùú"
    ),
    "portuguese": (
        " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
        "ÁÂÃÀÇÉÊÍÓÔÕÚÜáâãàçéêíóôõúü"
    ),
    "polish": (
        " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
        "ĄĆĘŁŃÓŚŹŻąćęłńóśźż"
    ),
    "russian": (
        " .,-:!\"'`^~+=*?(){}[]/\\|<>_0123456789"
        "абвгдежзийклмнопрстуфхцчшщъыьэюя"
        "АБВГДЕЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
    ),
    "chinese": (
        "·、丨丶丿乙亅一二三十丁厂七卜人入八九几儿了力乃刀又于干亏士工土才寸下大丈"
        "与万上小口山巾千川亿个勺久凡及夕丸广亡门义之尸弓己已子卫也女刃飞习叉马乡"
        "王木日月中水火山心牛手文方比毛气田目石立白皮出生用甲电龙年竹米羊耳肉自血"
        "舌舟虫衣西见角言谷豆里足车身雨青非鱼齿京金門面革飛食首香骨鬼高馬鳥魚麻黑"
        "龍鬱"
    ),
    "japanese": (
        "・、ぁあぃいぅうぇえぉおかきくけこさしすせそたちつてとなにぬねのはひふへほ"
        "まみむめもゃやゅゆょよらりるれろわをんアイウエオカキクケコサシスセソタチツ"
        "テトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワン一二三十人日月火山川田"
        "目日本語東京京都大阪名古屋漢字龍鬱"
    ),
    "korean": (
        "・ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊㅋㅌㅍㅎㅏㅑㅓㅕㅗㅛㅜㅠㅡㅣ가나다라마바사아자차카타파하"
        "고노도로모보소오조초코토포호국글금기김나날남너네누는다단달담당대더독동두드득"
        "들등디라락란람랑래러레로록론료루류률르른를름리마만말망매머메며면명모목무문"
        "물미민바박반받발방배백버번법베변별병보복본봉부북분불비빈사산살삼상새생서석"
        "선설성세소속손송수숙순술스슬습시식신실심십아악안알암앙애야약양어억언얼엄업"
        "에여역연열염영예오옥온올옹와완왕외요욕용우운울웃원월위유육윤율으은을음응의"
        "이익인일임입자작잔잘잠장재쟁저적전절점정제조족존종좌죄주죽준줄중즐지직진질"
        "집징차착찬찰참창채책처척천철첨첩청체초촉촌총최추축춘출충취측층치칙친칠침"
        "카칼커컨컬컴컵케코콘콜쿠쿨크큰키타탁탄탈탐탑탕태택터토통투트특티파판팔패퍼"
        "페편평포표푸품풍피필하학한할함합항해핵행향허헌험헤혀현혈협형혜호혹혼홀홍화"
        "확환황회획효후훈훌훔훼휘휴흉흑흔흘흙흡흥희히힘"
    ),
}


def pool_for(language: str) -> str:
    return POOLS[language]


def is_known(language: str) -> bool:
    return language in LANGUAGES
