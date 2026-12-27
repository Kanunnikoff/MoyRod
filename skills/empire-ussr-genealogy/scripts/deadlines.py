"""Срок учреждения и собственное напоминание различаются даже при совпадении дат."""

from datetime import date

from evidence import require

INACTIVE = {"закрыто", "отложено"}
ACTION = {
    "требуется действие",
    "требуется уточнение",
    "требуются документы",
    "предложена платная работа",
    "ожидает решения об оплате",
    "получены документы",
    "частичный ответ",
    "ожидает согласования",
    "проверить",
    "перенаправлено",
    "получен отрицательный ответ",
}


def iso(value):
    parsed = date.fromisoformat(value)
    require(parsed.isoformat() == value, "Дата должна иметь вид ГГГГ-ММ-ДД")
    return parsed


def agenda(row, extra, today):
    status = row["status"].strip().casefold()
    if status in INACTIVE:
        return 4, ""
    dates = []
    for item in extra.get("dates", []):
        if item.get("done"):
            continue
        dates.append((iso(item["on"]), item["kind"] + " · " + item["task"]))
    if row.get("next_date"):
        dates.append((iso(row["next_date"]), "Напоминание"))
    due = min(dates, default=None)
    label = ""
    if due:
        days = (due[0] - today).days
        label = f"{due[0]} · {due[1]}"
        if days <= 0:
            return 0, ("Сегодня" if not days else "Дата прошла") + " · " + label
    if status in ACTION:
        return 1, label or "Требуется решение"
    if due and days <= 7:
        return 2, label
    return 3, label
