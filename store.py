"""Saves calls and cancellations in a small database file (data.db)."""
import json, sqlite3


def run(sql, args=()):
    db = sqlite3.connect("data.db", timeout=5)
    try:
        with db:  # saves the change
            db.execute("create table if not exists calls(id integer primary key autoincrement, record text)")
            db.execute("create table if not exists cancelled(order_id text primary key)")
            cur = db.execute(sql, args)
            return cur.fetchall(), cur.lastrowid
    finally:
        db.close()


def cancelled():
    return {row[0] for row in run("select order_id from cancelled")[0]}


def mark_cancelled(order_id):
    run("insert or ignore into cancelled values (?)", (order_id,))


def reset_orders():
    run("delete from cancelled")


def save_call(record, number=None):
    number = number or run("insert into calls(record) values ('{}')")[1]
    record["call_id"] = f"CALL-{number:04d}"
    run("update calls set record=? where id=?", (json.dumps(record), number))
    return number


def list_calls():
    return [json.loads(r[0]) for r in run("select record from calls order by id desc")[0]]