from card_data import catalog
from print_info import error_print


def read_json(re_download=False):
    return {card["id"]: card for card in catalog(refresh=re_download).values()}


# 未知牌保留占位名称。只能显式刷新并通过同一版本的校验后才能替换缓存。
JSON_DICT = {}
_load_attempted = False


def query_json_dict(key):
    global JSON_DICT, _load_attempted

    if key == "":
        return "Unknown"

    if not _load_attempted:
        _load_attempted = True
        try:
            JSON_DICT = read_json(re_download=False)
        except Exception as exc:
            error_print(f"加载卡牌数据失败：{type(exc).__name__}: {exc}")
            JSON_DICT = {}

    if key in JSON_DICT:
        return JSON_DICT[key]["name"]

    error_print(f"出现未识别卡牌，使用占位名称继续：{key}")
    return f"Unknown:{key}"


def query_json_item(key):
    """返回 card_id 对应的完整卡牌数据 dict（未识别返回 None）。

    卡组上下文/发现策略需要读 name 之外的字段（spellSchool / type /
    text 关键字…），与 query_json_dict 共用同一份懒加载数据，不重复联网。
    """
    query_json_dict(key)
    return JSON_DICT.get(key)


if __name__ == "__main__":
    JSON_DICT = read_json()
    with open("id-name.txt", "w", encoding="utf8") as f:
        for key, val in JSON_DICT.items():
            f.write(key + " " + val["name"] + "\n")

    query_json_dict("SW_085t")
