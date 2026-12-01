"""Hand-labelled scenario fixtures. Each tuple describes one synthetic measurement."""
# The split is by task pattern. Holdout focuses on batch aggregation, asymmetric
# evidence and combinations of faults, beyond isolated development examples.
def row(value="9 µA",temp="25",vdd="3.3",batch="A",model="DEMO",day="2026-11-18",item="待机电流"):
    return [value,temp,vdd,batch,model,day,item]

def case(name,rows,want,logs=None,scope=None,labels=None):
    return dict(name=name,rows=rows,want=want,logs=logs or {},scope=scope,labels=labels)

DEV = [
case("tightened",[row()],{"A":"review"}),
case("boundary-new",[row("8 µA")],{"A":"pass"}),
case("boundary-old",[row("10 µA")],{"A":"review"}),
case("old-over",[row("11 µA")],{"A":"review"}),
case("nano",[row("7900 nA")],{"A":"pass"}),
case("milli",[row("0.009 mA")],{"A":"review"}),
case("bad-unit",[row("9 V")],{"A":"pending"}),
case("missing-temp",[row(temp="")],{"A":"pending"}),
case("log-temp",[row(temp="")],{"A":"review"},{"r1":["25","3.3"]}),
case("log-voltage",[row(vdd="")],{"A":"review"},{"r1":["25","3.3"]}),
case("temp-mismatch",[row(temp="85")],{"A":"retest"}),
case("voltage-mismatch",[row(vdd="1.8")],{"A":"retest"}),
case("other-model",[row(model="OTHER")],{}),
case("other-week",[row(day="2026-11-26")],{}),
case("other-item",[row(item="漏电流")],{}),
case("week-start",[row(day="2026-11-16")],{"A":"review"}),
case("week-end",[row(day="2026-11-22")],{"A":"review"}),
case("bad-value",[row("未知")],{"A":"pending"}),
case("incomplete-request",[row()],{},scope="检查 DEMO"),
case("unrecognized-limit",[row()],{},scope="只查电压低于 3V 的 DEMO 记录"),
]
HOLDOUT = [
case("covered-by-second",[row(temp="85"),row("7 µA")],{"A":"pass"},labels=["different_condition","pass"]),
case("mixed-review",[row("9 µA"),row("7 µA")],{"A":"review"},labels=["new_fail","pass"]),
case("two-missing-one-log",[row("7 µA",temp=""),row(temp="",batch="B")],{"A":"pass","B":"pending"},{"r1":["25","3.3"]},labels=["pass","unknown"]),
case("partial-log",[row(temp="",vdd="")],{"A":"pending"},{"r1":["25",""]},labels=["unknown"]),
case("conflicting-evidence",[row(vdd="")],{"A":"pending"},{"r1":["85","3.3"]},labels=["unknown"]),
case("off-condition-plus-unknown",[row(temp="85"),row(vdd="")],{"A":"pending"},labels=["different_condition","unknown"]),
case("log-shows-mismatch",[row(temp="")],{"A":"retest"},{"r1":["85","3.3"]},labels=["different_condition"]),
case("explicit-batch-and-period",[row(batch="B",day="2026-11-26"),row(day="2026-11-26")],{"B":"review"},scope="检查 DEMO 从 Rev. A 到 Rev. B 2026-11-25至2026-11-27的待机电流记录 只看批次B",labels=["new_fail"]),
case("unit-and-log",[row("0.008 mA",temp=""),row("8001 nA",batch="B")],{"A":"pass","B":"review"},{"r1":["25","3.3"]},labels=["pass","new_fail"]),
case("unsupported-range",[row()],{},scope="检查 DEMO 从 Rev. A 到 Rev. B 上周的待机电流记录 排除星期三"),
]

