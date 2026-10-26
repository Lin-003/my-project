#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Step 1: 基于正则的远距离监督自动标注 (Distant Supervision)
从本草纲目文本中自动识别实体，生成 BIO 标注数据用于训练初始 NER 模型。

实体类型（对齐项目申请书）:
  HERB       - 药名 (原 DRUG)
  ALIAS      - 别名 (新增) → 释名节 "一名xx"
  PROPERTY   - 性味 (四气五味毒性)
  MERIDIAN   - 归经 (新增) → "入肺经"
  INDICATION - 主治 (原 SYMPTOM 拓宽)
  FORMULA    - 附方 (方剂名)
  ORIGIN     - 产地 (新增) → "生xx山谷"
  PROCESSING - 炮制 (新增) → 修治节
  PART       - 药用部位 (新增) → "用根/用叶"
  HARVEST    - 采收 (新增) → "五月五日采"
  PERSON     - 人名 (医家)
  BOOK       - 书名 (引用典籍)

共 12 类实体，覆盖申请书要求的全部实体类型并保留人名/书名作为辅助标签。
"""

import json
import re
import os

# ============================================================
# 1. 实体词典 & 正则规则
# ============================================================

# 常见人名
KNOWN_PERSONS = [
    "时珍", "藏器", "弘景", "苏颂", "虞抟", "陈承", "禹锡", "之才",
    "思邈", "张机", "仲景", "华佗", "扁鹊", "淳于意", "葛洪",
    "陈藏器", "李时珍", "陶弘景", "刘禹锡", "雷敩",
    "大明", "吴普", "李当之", "甄权", "萧炳", "马志", "大明",
    "日华子", "孙思邈", "王好古", "张元素", "李杲", "朱震亨",
    "成无己", "王冰", "寇宗奭", "苏恭", "韩保升", "孟诜",
    "陈士良", "陈藏器", "刘完素", "张子和", "李东垣",
    "汪机", "薛己", "王纶", "刘纯", "杨士瀛", "严用和",
    "赵佶", "钱乙", "庞安时", "许叔微", "陈自明",
]

# 主治/病证关键词 (原 SYMPTOM → 现 INDICATION，拓宽)
INDICATION_KEYWORDS = [
    # 内科
    "伤寒", "中风", "疟疾", "霍乱", "呕吐", "泄泻", "痢疾", "便秘",
    "黄疸", "水肿", "臌胀", "消渴", "遗精", "阳痿", "遗尿", "癃闭",
    "淋证", "尿血", "咳血", "吐血", "衄血", "便血", "咯血",
    "头痛", "眩晕", "胸痹", "心痛", "胁痛", "胃痛", "腹痛", "腰痛",
    "痹证", "痿证", "痉证", "厥证", "脱证", "痫证", "癫狂",
    "不寐", "多寐", "健忘", "怔忡", "百合病", "狐惑",
    "发热", "恶寒", "汗出", "无汗", "寒热", "往来寒热",
    "鼻塞", "流涕", "咳嗽", "气喘", "痰饮", "哮证",
    # 外科
    "疮疡", "痈疽", "疔疮", "疖肿", "丹毒", "瘰疬", "瘿瘤",
    "乳痈", "肠痈", "痔疮", "脱肛", "疝气", "跌打损伤",
    "金疮", "烧伤", "冻疮", "漆疮", "疥癣", "白癜风",
    "麻风", "杨梅疮",
    # 五官
    "目赤", "目翳", "青盲", "夜盲", "耳鸣", "耳聋", "鼻渊",
    "喉痹", "口疮", "牙痛", "齿衄",
    # 妇科
    "崩漏", "带下", "经闭", "痛经", "不孕", "恶阻", "难产",
    "乳少", "阴挺",
    # 儿科
    "惊风", "疳积", "麻疹", "水痘", "痄腮",
    # 其他
    "中毒", "诸疮", "诸风", "诸热", "中恶", "客忤",
    "烦热", "烦闷", "热痢", "痰厥", "反胃", "霍乱",
    "风瘙", "蛊毒", "百虫", "诸毒", "疫疠", "温疫",
    "虚劳", "痨瘵", "痰火", "积聚", "癥瘕", "痞块",
    # 拓宽: 更多常见主治病证
    "风热", "风寒", "风毒", "风湿", "风痹", "风痒",
    "热毒", "湿毒", "暑热", "燥热", "火毒",
    "痰热", "痰湿", "痰壅", "痰喘", "痰嗽",
    "积滞", "食积", "酒毒", "蛊胀",
    "血热", "血瘀", "血虚", "血痢", "血淋",
    "气滞", "气逆", "气痛",
    "筋急", "骨痛", "骨蒸", "髓枯",
]

# 书名关键词
BOOK_KEYWORDS = [
    "本经", "别录", "纲目", "拾遗", "嘉祐", "嘉", "药性",
    "日华", "开宝", "图经", "食疗", "食性", "蜀本",
    "药录", "药对", "吴普", "雷公", "大明一统",
    "千金", "外台", "圣惠", "肘后", "梅师", "集验",
    "古今录验", "广济", "近效", "简要济众", "兵部手集",
    "经验", "博济", "圣济", "本事", "三因", "济生",
    "和剂", "百一", "卫生", "易简", "直指", "仁存",
    "瑞竹堂", "奇效", "袖珍", "乾坤", "保寿堂", "摘玄",
    "集玄", "集简", "简便", "救急", "经验良方",
    "医学正传", "十洲记", "洞冥记", "淮南子", "吕氏春秋",
    "尔雅", "说文", "周礼", "考工记", "搜神记",
    "河图括地象", "瑞应图", "释名", "山海经",
    "博物志", "拾遗记", "晋中兴书", "列星图",
    "一统志", "方国志", "后汉书", "南史",
    "管子", "素问", "灵枢", "灵枢经",
    "灵苑", "百一选方", "全幼心鉴", "活幼口议",
    "濒湖集简方", "谈野翁试验方",
    "笔谈", "梦溪笔谈",
    "食疗本草", "本草拾遗", "证类本草",
    "伤寒论", "金匮要略", "千金要方", "千金翼方",
    "太平惠民和剂局方",
]

# 归经关键词 (MERIDIAN)
MERIDIAN_TARGETS = [
    "肺经", "大肠经", "胃经", "脾经", "心经", "小肠经",
    "膀胱经", "肾经", "心包经", "三焦经", "胆经", "肝经",
    "太阴经", "少阴经", "厥阴经", "阳明经", "太阳经", "少阳经",
    "手太阴经", "手少阴经", "手厥阴经", "手阳明经", "手太阳经", "手少阳经",
    "足太阴经", "足少阴经", "足厥阴经", "足阳明经", "足太阳经", "足少阳经",
    "十二经", "诸经", "百脉",
]

# 药用部位关键词 (PART)
PART_KEYWORDS = [
    "根", "茎", "叶", "花", "实", "子", "皮", "仁",
    "核", "壳", "脂", "汁", "霜", "粉", "苗", "芽",
    "心", "肉", "瓤", "须", "节", "梢", "蒂", "头",
    "穗", "荚", "萼", "瓣", "蕊", "花叶", "根皮", "根茎",
]

# 采收时间关键词 (HARVEST)
MONTH_NAMES = [
    "正月", "二月", "三月", "四月", "五月", "六月",
    "七月", "八月", "九月", "十月", "十一月", "十二月",
]

SEASON_NAMES = ["春", "夏", "秋", "冬"]

# ============================================================
# 2. 正则规则定义
# ============================================================

# 书名《...》
RE_BOOK = re.compile(r'《([^》]+)》')

# 括号内引用 （...）
RE_PAREN_NAME = re.compile(r'（([^）]*)）')

# 人名曰/曰∶ 模式
RE_PERSON_SAYS = re.compile(
    r'(时珍|藏器|弘景|苏颂|虞抟|陈承|禹锡|之才|思邈|仲景|华佗|葛洪'
    r'|颖|大明|吴普|甄权|萧炳|马志|日华|孙思邈|王好古|张元素|李杲'
    r'|朱震亨|成无己|王冰|寇宗奭|苏恭|韩保升|孟诜|陈士良|陈藏器'
    r'|刘完素|张子和|李东垣|汪机|薛己|王纶|刘纯|杨士瀛|严用和'
    r'|赵佶|钱乙|庞安时|许叔微|陈自明|张机|淳于意|承|宗奭|保升'
    r'|诜|杲|震亨|机|已|纶|纯|士瀛|用和|佶|乙|安时|叔微|自明'
    r'|子和|东垣|完素|好古|元素)曰'
)

# 性味: 甘，平，无毒。 / 辛，热，微毒。
RE_PROPERTY = re.compile(r'([甘辛苦酸咸涩淡]+)[，,]([温热平凉寒]+)[，,](有?小?大?微?无?毒)')

# 方剂名: X汤/X丸/X散/X丹/X膏/X酒/X饮/X煎
RE_FORMULA = re.compile(r'([\u4e00-\u9fff]{2,15}(?:汤|丸|散|丹|膏|酒|饮|煎)(?!服|用|药|水|盏|碗|杯|煮|入|量|多|少|时|日|之|也|耳|乎|者|而|又|从|自|至|以|为|于|与|则|如|所|其|此|彼|不|无|非|未|勿|毋|莫|每|各|凡|或|若|且|但|因|故|虽|然|乃|必|宜|当|可|能|须|应|具|须臾|寻常))')

# 别名: 一名xx / 又名xx / 俗名xx
RE_ALIAS_1 = re.compile(r'一名([\u4e00-\u9fff]{1,8})')
RE_ALIAS_2 = re.compile(r'又名([\u4e00-\u9fff]{1,8})')
RE_ALIAS_3 = re.compile(r'俗名([\u4e00-\u9fff]{1,8})')

# 归经: 入xx经 / 归xx经 / 行xx经
RE_MERIDIAN = re.compile(
    r'(?:入|归|走|行|通|达)'
    r'(?:手(?:太阴|少阴|厥阴|阳明|太阳|少阳)|足(?:太阴|少阴|厥阴|阳明|太阳|少阳)'
    r'|太阴|少阴|厥阴|阳明|太阳|少阳|十二|诸|百脉'
    r'|肺|大肠|胃|脾|心|小肠|膀胱|肾|心包|三焦|胆|肝)'
    r'经?脉?'
)

# 产地: 生xx山谷/川谷/湿地 等 (主要在集解/释名节)
RE_ORIGIN = re.compile(
    r'生[\u4e00-\u9fff]{2,12}'
    r'(?:山谷|川谷|泽中|田野|山中|湿地|地|间|中|畔|旁|下|内|边|处|者)'
)

# 炮制: 修治节特有模式
RE_PROCESSING = re.compile(
    r'(?:捣|研|烧|炒|蒸|煮|炙|煅|焙|炮|煨|淬|飞|曝|晒|浸|洗|切|剉|锉|磨|筛)'
    r'(?:[\u4e00-\u9fff]{0,6})'
    r'(?:干|熟|透|酥|黄|焦|黑|赤|过|用|末|粉|细|匀|烂|软)'
)

# 药用部位: 用根/用叶/用子 等
RE_PART = re.compile(
    r'(?:用|取|以)([\u4e00-\u9fff]{0,4})'
    r'(根|茎|叶|花|实|子|皮|仁|核|壳|脂|汁|霜|粉|苗|芽|心|肉|瓤|须|节|梢|蒂|头|穗)'
)

# 采收: xx月xx日采 / xx月采 / 春/夏/秋/冬采
RE_HARVEST = re.compile(
    r'(?:正月|二月|三月|四月|五月|六月|七月|八月'
    r'|九月|十月|十一月|十二月|[一二三四五六七八九]月|春|夏|秋|冬)'
    r'[\u4e00-\u9fff]{0,6}采'
)

# ============================================================
# 3. 标注函数
# ============================================================

def char_tokenize(text):
    return list(text)


def auto_label_text(text, drug_name=None, section=''):
    """
    对一段文本应用规则，生成字符级BIO标签。
    返回: (chars_list, labels_list)
    """
    chars = char_tokenize(text)
    n = len(chars)
    labels = ['O'] * n
    spans = []

    def add_span(start, end, label):
        if start < 0 or end > n or start >= end:
            return
        for s, e, _ in spans:
            if not (end <= s or start >= e):
                return  # 重叠，跳过
        spans.append((start, end, label))
        for i in range(start, end):
            labels[i] = f'B-{label}' if i == start else f'I-{label}'

    # --- 优先级1: 人名曰 (最高优先级，避免被其他规则打断) ---
    for m in RE_PERSON_SAYS.finditer(text):
        add_span(m.start(), m.end() - 1, 'PERSON')

    # --- 书名《...》---
    for m in RE_BOOK.finditer(text):
        add_span(m.start() + 1, m.end() - 1, 'BOOK')

    # --- 括号内引用 (可能包含人名、书名) ---
    for m in RE_PAREN_NAME.finditer(text):
        inner = m.group(1)
        if inner.startswith('《') and inner.endswith('》'):
            add_span(m.start() + 2, m.end() - 2, 'BOOK')
        elif inner in KNOWN_PERSONS:
            add_span(m.start() + 1, m.end() - 1, 'PERSON')

    # --- 性味 (优先匹配，因为模式非常明确) ---
    for m in RE_PROPERTY.finditer(text):
        add_span(m.start(), m.end(), 'PROPERTY')

    # --- 归经 (入xx经) ---
    for m in RE_MERIDIAN.finditer(text):
        add_span(m.start(), m.end(), 'MERIDIAN')

    # --- 方剂名 X汤/X丸/X散 ---
    for m in RE_FORMULA.finditer(text):
        formula = m.group(1)
        if len(formula) >= 3:
            add_span(m.start(), m.end(), 'FORMULA')

    # --- 别名 (一名/又名/俗名) ---
    for m in RE_ALIAS_1.finditer(text):
        add_span(m.start(), m.end(), 'ALIAS')
    for m in RE_ALIAS_2.finditer(text):
        add_span(m.start(), m.end(), 'ALIAS')
    for m in RE_ALIAS_3.finditer(text):
        add_span(m.start(), m.end(), 'ALIAS')

    # --- 主治/病证关键词 ---
    sorted_indications = sorted(INDICATION_KEYWORDS, key=len, reverse=True)
    for indication in sorted_indications:
        pos = 0
        while True:
            pos = text.find(indication, pos)
            if pos == -1:
                break
            add_span(pos, pos + len(indication), 'INDICATION')
            pos += 1

    # --- 药名 HERB ---
    if drug_name and len(drug_name) >= 2:
        pos = 0
        while True:
            pos = text.find(drug_name, pos)
            if pos == -1:
                break
            add_span(pos, pos + len(drug_name), 'HERB')
            pos += 1

    # --- 产地 (主要在集解/释名节) ---
    for m in RE_ORIGIN.finditer(text):
        add_span(m.start(), m.end(), 'ORIGIN')

    # --- 采收 ---
    for m in RE_HARVEST.finditer(text):
        add_span(m.start(), m.end(), 'HARVEST')

    # --- 炮制 (修治节为主，但其他节也有) ---
    for m in RE_PROCESSING.finditer(text):
        add_span(m.start(), m.end(), 'PROCESSING')

    # --- 药用部位 ---
    for m in RE_PART.finditer(text):
        add_span(m.start(), m.end(), 'PART')

    return chars, labels


def has_any_entity(labels):
    return any(l != 'O' for l in labels)


# ============================================================
# 4. 主流程
# ============================================================

def main():
    input_file = os.path.join(os.path.dirname(__file__), '本草纲目_labelstudio_split.json')
    with open(input_file, 'r', encoding='utf-8') as f:
        data = json.load(f)

    print(f"总任务数: {len(data)}")

    labeled_data = []
    stats = {"total": 0, "labeled": 0, "entities": {}}

    for item in data:
        text = item['data']['text']
        meta = json.loads(item['data']['meta'])
        drug_name = meta.get('name', '')
        section = meta.get('section', '')

        chars, labels = auto_label_text(text, drug_name=drug_name, section=section)

        if has_any_entity(labels):
            for l in labels:
                if l.startswith('B-'):
                    etype = l[2:]
                    stats["entities"][etype] = stats["entities"].get(etype, 0) + 1

            labeled_data.append({
                "chars": chars,
                "labels": labels,
                "meta": meta
            })
            stats["labeled"] += 1

        stats["total"] += 1
        if stats["total"] % 1000 == 0:
            print(f"  进度: {stats['total']}/{len(data)} ...")

    print(f"\n=== 标注统计 ===")
    print(f"总条目: {stats['total']}")
    print(f"含实体条目: {stats['labeled']} ({stats['labeled']/max(stats['total'],1)*100:.1f}%)")
    print(f"\n实体分布 (共 {sum(stats['entities'].values())} 个):")
    for etype, count in sorted(stats["entities"].items(), key=lambda x: -x[1]):
        bar = '█' * max(1, count * 40 // max(stats["entities"].values()))
        print(f"  {etype:14s} {count:>6d}  {bar}")

    # 按章节优先级排列训练数据
    priority_sections = ['气味', '主治', '发明', '附方', '集解', '释名', '修治']
    train_data = []
    for section in priority_sections:
        train_data.extend([d for d in labeled_data if d['meta'].get('section') == section])
    other_data = [d for d in labeled_data if d['meta'].get('section') not in priority_sections]
    train_data.extend(other_data)

    print(f"\n训练数据总量: {len(train_data)}")

    # 保存
    output_file = os.path.join(os.path.dirname(__file__), 'labeled_bio.json')
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(train_data, f, ensure_ascii=False, indent=2)
    print(f"已保存: {output_file}")

    return train_data


if __name__ == '__main__':
    main()
