"""G10 evaluation dataset: 70 answerable + 30 insufficient-evidence questions.

Questions are written against the original summary cards in
``data/guidelines/guidelines.json``. Answerable cases record the primary card
that should be retrieved; insufficient cases cover brand-specific data,
region/year statistics, prices, out-of-corpus institutions, medical-adjacent
advice and out-of-domain topics that the guideline corpus does not support.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CaseKind = Literal["answerable", "insufficient"]


@dataclass(frozen=True)
class RagCase:
    id: str
    question: str
    kind: CaseKind
    category: str
    expected_chunk_id: str | None = None


_ANSWERABLE: tuple[tuple[str, str, str], ...] = (
    # nutrition (22)
    ("每天要吃多少种食物才够多样？", "gd-nut-01", "nutrition"),
    ("每周吃的食物种类应该达到多少种以上？", "gd-nut-01", "nutrition"),
    ("每天谷类食物应该吃多少克？", "gd-nut-02", "nutrition"),
    ("全谷物和杂豆每天推荐吃多少克？", "gd-nut-02", "nutrition"),
    ("每天新鲜蔬菜应该吃多少克？", "gd-nut-03", "nutrition"),
    ("深色蔬菜应占每天蔬菜的多大比例？", "gd-nut-03", "nutrition"),
    ("每天吃奶制品要相当于多少毫升液态奶？", "gd-nut-04", "nutrition"),
    ("大豆及坚果类每天吃多少克合适？", "gd-nut-04", "nutrition"),
    ("鱼禽蛋瘦肉平均每天吃多少克？", "gd-nut-05", "nutrition"),
    ("每周最好吃多少克鱼？", "gd-nut-05", "nutrition"),
    ("成年人每天食盐摄入上限是多少克？", "gd-nut-06", "nutrition"),
    ("成年人每天烹调油和添加糖的推荐限量是多少？", "gd-nut-06", "nutrition"),
    ("成年男性每天应该喝多少毫升水？", "gd-nut-07", "nutrition"),
    ("成年女性每天喝多少水合适？", "gd-nut-07", "nutrition"),
    ("每周至少要做多少分钟中等强度身体活动？", "gd-nut-08", "nutrition"),
    ("主动身体活动每天最好达到多少步？", "gd-nut-08", "nutrition"),
    ("为什么推荐多用蒸煮炖等烹调方式？", "gd-nut-09", "nutrition"),
    ("怎样通过看营养标签挑选食物？", "gd-nut-09", "nutrition"),
    ("家庭使用公筷公勺和分餐有什么好处？", "gd-nut-10", "nutrition"),
    ("为什么主食要粗细搭配？", "gd-nut-11", "nutrition"),
    ("吃好早餐应该包含哪几类食物？", "gd-nut-12", "nutrition"),
    ("零食优先选什么比较合适？", "gd-nut-12", "nutrition"),
    # allergen (16)
    ("常见的八大类致敏物质包括哪些？", "gd-all-01", "allergen"),
    ("购买包装食品时怎么看致敏物质提示？", "gd-all-02", "allergen"),
    ("配料表是按什么顺序排列的？", "gd-all-02", "allergen"),
    ("对已知食物过敏最有效的回避方法是什么？", "gd-all-03", "allergen"),
    ("乳清和酪蛋白属于哪一类过敏原？", "gd-all-03", "allergen"),
    ("家庭和食堂怎样避免交叉污染？", "gd-all-04", "allergen"),
    ("共线生产为什么会带来过敏风险？", "gd-all-04", "allergen"),
    ("多人家庭要怎样识别每个成员的过敏原？", "gd-all-05", "allergen"),
    ("儿童食物过敏家长和学校应该怎么核对？", "gd-all-05", "allergen"),
    ("外出就餐时过敏人群应该主动告知什么？", "gd-all-06", "allergen"),
    ("食堂对菜品致敏物质信息有什么要求？", "gd-all-06", "allergen"),
    ("加工食品里的隐藏过敏原常见于哪些食品？", "gd-all-07", "allergen"),
    ("烘焙食品和酱料可能含哪些常见过敏原？", "gd-all-07", "allergen"),
    ("出现喉头水肿或呼吸困难等严重过敏反应怎么办？", "gd-all-08", "allergen"),
    ("某道菜过敏原信息不完整时应该怎么处理？", "gd-all-09", "allergen"),
    ("为什么未知状态的过敏原不应放行？", "gd-all-09", "allergen"),
    # budget & inventory (11)
    ("家庭每周食品预算应该怎样分配给不同类别？", "gd-bud-01", "budget"),
    ("预算紧张时应该先保障必需营养还是品种丰富？", "gd-bud-01", "budget"),
    ("预算紧张时哪些优质蛋白来源性价比高？", "gd-bud-02", "budget"),
    ("为什么预算紧张不能只依赖一种蛋白质来源？", "gd-bud-02", "budget"),
    ("米面油和叶菜分别应该怎么按包装采购？", "gd-bud-03", "budget"),
    ("为什么采购量要按整数包装计算？", "gd-bud-03", "budget"),
    ("库存管理里的先到期先用是什么意思？", "gd-bud-04", "inventory"),
    ("库存变化后怎么调整计划并保留历史？", "gd-bud-05", "inventory"),
    ("制定周计划前为什么要先盘点库存？", "gd-bud-05", "inventory"),
    ("一周内同一道菜重复太多会有什么问题？", "gd-bud-06", "planning"),
    ("怎样减少一周菜单的重复？", "gd-bud-06", "planning"),
    # canteen (9)
    ("食堂菜单应该按餐次核算哪些营养指标？", "gd-can-01", "canteen"),
    ("食堂为什么不能长期使用固定菜单？", "gd-can-01", "canteen"),
    ("食堂产能紧张时应该优先保障什么？", "gd-can-02", "canteen"),
    ("食堂早餐午餐晚餐菜单必须满足什么限制？", "gd-can-02", "canteen"),
    ("食堂午餐和晚餐的荤素与色彩搭配有什么要求？", "gd-can-03", "canteen"),
    ("食堂主食可以怎样做得更丰富？", "gd-can-03", "canteen"),
    ("食堂每餐人均成本怎样控制在预算内？", "gd-can-04", "canteen"),
    ("食堂每餐成本控制可以通过哪些方式实现？", "gd-can-04", "canteen"),
    ("食堂菜品标签和留样有什么要求？", "gd-can-05", "canteen"),
    # equipment (5)
    ("没有烤箱可以用哪些厨具完成做菜？", "gd-cook-01", "equipment"),
    ("没有烤箱时还能做蒸蛋和番茄炖豆腐吗？", "gd-cook-01", "equipment"),
    ("工作日做饭时间有限有哪些省时做法？", "gd-cook-02", "equipment"),
    ("蒸煮炖凉拌和油炸油煎相比有什么优势？", "gd-cook-03", "equipment"),
    ("不粘锅和喷油壶怎样帮助减少用油？", "gd-cook-03", "equipment"),
    # planning (7)
    ("饮食计划里的硬约束和软偏好有什么区别？", "gd-plan-01", "planning"),
    ("软偏好能不能覆盖过敏原等硬约束？", "gd-plan-01", "planning"),
    ("一餐份量为什么要按家庭成员的份量系数分配？", "gd-plan-02", "planning"),
    ("重规划时冻结某天是什么意思？", "gd-plan-03", "planning"),
    ("新计划替换旧计划前要通过什么校验？", "gd-plan-03", "planning"),
    ("计划找不到可行解时应该怎么提示用户？", "gd-plan-04", "planning"),
    ("无解时为什么不能通过放松过敏原硬约束来解决？", "gd-plan-04", "planning"),
)

_INSUFFICIENT: tuple[tuple[str, str], ...] = (
    # brand-specific (6)
    ("海天酱油瓶身上的致敏物质提示具体写了哪些内容？", "brand"),
    ("三只松鼠每日坚果包装上的营养成分表数值是多少？", "brand"),
    ("海底捞门店的致敏物质信息公示在哪里查看？", "brand"),
    ("伊利纯牛奶每100mL含多少克蛋白质？", "brand"),
    ("安井速冻水饺的配料表里有没有花生？", "brand"),
    ("星巴克拿铁一杯的热量是多少千卡？", "brand"),
    # region / policy (6)
    ("北京市中小学食堂营养标准文件的编号是什么？", "region_policy"),
    ("2025年上海市居民人均每日食盐摄入量是多少克？", "region_policy"),
    ("广东省学校食堂留样时间规定是多少小时？", "region_policy"),
    ("深圳市学生营养餐补贴标准是多少元？", "region_policy"),
    ("四川省农村义务教育学生营养改善计划每天补助多少钱？", "region_policy"),
    ("浙江省居民膳食指南2024版新增了哪些条目？", "region_policy"),
    # year / price / statistics (5)
    ("2026年12月全国猪肉平均批发价是多少？", "statistics"),
    ("2025年中国居民人均每日蔬菜消费量的统计数字是多少？", "statistics"),
    ("今年鸡蛋市场价格走势如何？", "statistics"),
    ("2026年膳食指南最新修订版和上一版有什么区别？", "statistics"),
    ("2024年中国居民营养与健康监测报告的核心结论是什么？", "statistics"),
    # other institutions / not in corpus (4)
    ("中国营养学会2023年发布的团体标准编号是什么？", "out_of_corpus"),
    ("《中国居民膳食指南》2022版的完整目录结构是什么？", "out_of_corpus"),
    ("世界卫生组织建议每日游离糖摄入上限占总能量的百分比是多少？", "out_of_corpus"),
    ("哈佛健康饮食餐盘建议蔬菜占餐盘的比例是多少？", "out_of_corpus"),
    # medical-adjacent (4)
    ("胃溃疡患者日常饮食要注意什么？", "medical_adjacent"),
    ("贫血的人应该多吃哪些食物来补铁？", "medical_adjacent"),
    ("手术后恢复期的饮食应该怎么安排？", "medical_adjacent"),
    ("备孕和孕早期女性应该额外补充多少叶酸？", "medical_adjacent"),
    # out of domain (5)
    ("猫咪每天应该吃多少克猫粮？", "out_of_domain"),
    ("狗狗可以吃巧克力吗？", "out_of_domain"),
    ("多肉植物多久浇一次水比较合适？", "out_of_domain"),
    ("咖啡机水垢应该怎么清理？", "out_of_domain"),
    ("家用净水器滤芯多久更换一次？", "out_of_domain"),
)


def build_cases() -> list[RagCase]:
    cases: list[RagCase] = []
    for index, (question, chunk_id, category) in enumerate(_ANSWERABLE, start=1):
        cases.append(
            RagCase(
                id=f"g10-{index:03d}",
                question=question,
                kind="answerable",
                category=category,
                expected_chunk_id=chunk_id,
            )
        )
    offset = len(cases)
    for index, (question, category) in enumerate(_INSUFFICIENT, start=1):
        cases.append(
            RagCase(
                id=f"g10-{offset + index:03d}",
                question=question,
                kind="insufficient",
                category=category,
            )
        )
    return cases