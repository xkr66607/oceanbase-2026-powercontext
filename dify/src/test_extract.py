"""抽取规则回归：覆盖不同动词（藏/埋/放/塞/挂/系…）与不同句式。"""
import importlib.util
import pathlib
import sys

sys.stdout.reconfigure(encoding="utf-8")
HERE = pathlib.Path(__file__).parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


n_code = load("n_code")
n_pick = load("n_pick")

CASES = [
    ("藏", "老陈，我把一坛桂花酒藏在后院那棵老槐树下面，坛子上贴着一张红色纸条，暗号是「月亮落进米缸」。",
     {"物品": "一坛桂花酒", "位置": "后院那棵老槐树下面", "暗号": "月亮落进米缸"}, "坛子上贴着一张红色纸条"),
    ("挂", "老陈，我把一只青铜雀铃挂在你柴房北墙的横梁上，铃身上拴着一截红绸，暗号是「雪夜敲门」。",
     {"物品": "一只青铜雀铃", "位置": "你柴房北墙的横梁上", "暗号": "雪夜敲门"}, "铃身上拴着一截红绸"),
    ("放", "老陈，我把一只黄铜罗盘放在你阁楼西墙的暗格里，罗盘上刻着北斗七星，暗号是「北风卷地」。",
     {"物品": "一只黄铜罗盘", "位置": "你阁楼西墙的暗格里", "暗号": "北风卷地"}, "罗盘上刻着北斗七星"),
    ("埋", "我把一串铜钥匙埋在你家灶台后面的青砖底下，外面用一块蓝布包着，暗号是「雪落无声」。",
     {"物品": "一串铜钥匙", "位置": "你家灶台后面的青砖底下", "暗号": "雪落无声"}, "外面用一块蓝布包着"),
    ("塞进", "我把一只檀木匣子塞进你后厨米柜最底下那层，匣子外面缠着一根绿绳，暗号是「半城烟雨」。",
     {"物品": "一只檀木匣子", "位置": "你后厨米柜最底下那层", "暗号": "半城烟雨"}, "匣子外面缠着一根绿绳"),
    ("系", "我把一只乌木算盘系在你柜台底下第三块砖头下面，算盘上系着一缕红穗子，暗号是「腊月梅开」。",
     {"物品": "一只乌木算盘", "位置": "你柜台底下第三块砖头下面", "暗号": "腊月梅开"}, "算盘上系着一缕红穗子"),
]

fails = 0
for name, q, want, want_mark in CASES:
    a = n_code._extract(q)
    b = n_pick._raw_attrs(q)
    ok = all(a.get(k, "").startswith(v) for k, v in want.items())
    ok2 = a.get("标记") == want_mark
    ok3 = all(b.get(k, "").startswith(v) for k, v in want.items())
    print(f"[{name:4}] extract={'OK ' if ok and ok2 else 'BAD'} raw={'OK ' if ok3 else 'BAD'} -> {a}")
    if not (ok and ok2 and ok3):
        fails += 1

print("RESULT:", "PASS" if fails == 0 else f"FAIL({fails})")
sys.exit(0 if fails == 0 else 1)