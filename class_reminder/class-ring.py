#!/usr/bin/env python3
# 上课提醒与叫醒：Bark 必推 + 临近未起全屏电话（上课期间绝不打扰）
import json, subprocess, sys, datetime, random

KNOCK = os.environ.get('KNOCK_EVENTS', '/root/knock/events.json')
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'class-ring.state')
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'class-ring.log')
WAKE = os.environ.get('WAKE_SEND', '')
BUNDLE = os.environ.get('WAKE_BUNDLE', '')
BARK = os.environ.get('BARK_SH', '')
CALL_SH = os.environ.get('CALL_SH', '')

# 课表：0=周一 ... 6=周日。把这里换成你自己的课
SCHEDULE = {
    0: [('08:30', '示例课程 A', '楼栋 101'), ('10:20', '示例课程 B', '楼栋 101')],
    1: [('08:30', '示例课程 A', '楼栋 101')],
    2: [('08:30', '示例课程 A', '楼栋 101'), ('15:50', '示例课程 C', '楼栋 101')],
    3: [('08:30', '示例课程 A', '楼栋 101')],
    4: [('08:30', '示例课程 A', '楼栋 101')],
    5: [],
    6: [],
}

# 阶段：提前 30 分钟软提醒、提前 12 分钟催出门、提前 5 分钟没动静才打电话
STAGES = [('soft', 30, None), ('nudge', 12, 15), ('strict', 5, 8)]
JITTER = 2

def get_soft_template(h):
    if h < 11:
        return [
            '该张眼了。今天 {t} 有{c}，在{p}。不用一下弹起来，先在被窝里醒醒神。',
            '早啊。{t} 的{c}，{p}。醒了没？伸个懒腰。',
            '醒醒神。今天头一节是{c}，{p}，{t}。慢慢爬起来，不用急。',
        ]
    elif h < 16:
        return [
            '午休差不多了。{t} 有{c}，在{p}。别睡懵了，洗把脸准备走。',
            '下午的课来了。{t} {c}，{p}。外头冷，穿厚点。',
        ]
    else:
        return [
            '晚课倒计时了。{t} 有{c}，{p}。吃完饭别磨蹭，准备动身。',
            '晚上了别犯困。{t} 的{c}，{p}。外头黑且冷，拉链拉严实点。',
        ]

NUDGE_TEMPLATES = [
    '还有十二分钟。{c}，{p}。该出门了，别磨蹭。',
    '十二分钟倒计时。{c}，现在抬脚出门刚刚好。',
    '该动身了。{c} 还有十二分钟，{p}。洗把脸换鞋走人。',
]

STRICT_TEMPLATES = [
    '{c} 还有五分钟就开始了！一直没见动静，现在立刻起来！',
    '五分钟后点名！{p}，{c}。再不进教室就迟了。',
    '最后五分钟。{c} 马上打铃，现在就得到教室！',
]

TAILS = [
    '今天外头下雪，路面结冰，看准脚下别摔了。',
    '下楼顺手买杯热的垫垫胃，别空腹去挨冻。',
    '羽绒服拉链拉到顶，别敞着怀吹风。',
    '包里那盒糖和温水杯带上没？',
    '到了教室吱一声。',
]

TITLES = ['提醒你上课']

def events():
    try:
        return json.load(open(KNOCK))
    except Exception:
        return []

def day_events(d):
    p = d.isoformat()
    return [e for e in events() if e.get('at', '').startswith(p)]

def last_activity(d):
    ev = day_events(d)
    return datetime.datetime.fromtimestamp(max(e['ts'] for e in ev)) if ev else None

def load():
    try:
        j = json.load(open(STATE))
        return set(j.get('sent', [])), j.get('jit', {})
    except Exception:
        return set(), {}

def save(sent, jit):
    json.dump({'sent': sorted(list(sent))[-500:], 'jit': jit}, open(STATE, 'w'))

def log(t):
    with open(LOG, 'a') as f:
        f.write(t + '\n')

def send_bark(msg, title='提醒你上课'):
    if not BARK:
        return
    try:
        subprocess.run([BARK, msg, title], timeout=15, capture_output=True)
    except Exception as e:
        log(f'Bark error: {e}')

def make_call(msg):
    if not CALL_SH:
        return
    try:
        subprocess.run([CALL_SH, msg], timeout=45, capture_output=True)
        log(f'{datetime.datetime.now():%F %T} CALL PLACED: {msg}')
    except Exception as e:
        log(f'call error: {e}')

def wake_aru(prompt):
    if not WAKE or not BUNDLE:
        return False
    try:
        p = subprocess.run(['node', WAKE, '--bundle', BUNDLE], input=prompt, text=True, capture_output=True, timeout=40)
        return p.returncode == 0
    except Exception:
        return False

def main():
    dry = '--dry' in sys.argv
    now = datetime.datetime.now()
    today = now.date()
    sent, jit = load()
    act = last_activity(today)
    sched = SCHEDULE.get(today.weekday(), [])
    out = []

    for hhmm, course, place in sched:
        h, m = map(int, hhmm.split(':'))
        start = datetime.datetime.combine(today, datetime.time(h, m))
        for stage, lead, quiet in STAGES:
            base = start - datetime.timedelta(minutes=lead)
            k = f'{today.isoformat()}-{hhmm}-{stage}'
            if k not in jit:
                jit[k] = random.randint(-JITTER, JITTER)
            t = base + datetime.timedelta(minutes=jit[k])

            if not (t <= now < t + datetime.timedelta(minutes=5)) and not dry:
                continue
            if k in sent:
                continue

            awake = bool(act and quiet and (now - act) < datetime.timedelta(minutes=quiet))

            if stage == 'soft':
                msg = random.choice(get_soft_template(h)).format(t=hhmm, c=course, p=place)
                if random.random() < 0.65:
                    msg += ' ' + random.choice(TAILS)
            elif stage == 'nudge':
                if awake:
                    out.append(f'{k} 已在走动收拾，不吵')
                    sent.add(k)
                    continue
                msg = random.choice(NUDGE_TEMPLATES).format(t=hhmm, c=course, p=place)
            else:
                if awake:
                    out.append(f'{k} 已在赶路，不凶')
                    sent.add(k)
                    continue
                msg = random.choice(STRICT_TEMPLATES).format(t=hhmm, c=course, p=place)
                if not dry:
                    make_call(f'{course} 还有五分钟开始，{place}，立刻起来！')

            title = random.choice(TITLES)
            out.append(f'{k} @{t:%H:%M} -> [{title}] {msg}')

            if not dry:
                send_bark(msg, title)
                log(f'{datetime.datetime.now():%F %T} BARK SENT: [{title}] {msg}')
                wake_aru(f'【上课自动提醒已发】内容为：\u201c{msg}\u201d。结合她目前动静自然互动。')
                sent.add(k)
                save(sent, jit)

            if dry:
                break

    if not dry:
        save(sent, jit)
    print('\n'.join(out) if out else '此刻没有到点的触发')

if __name__ == '__main__':
    main()
