#!/usr/bin/env python3
import http.server
import sqlite3
import json
import os
import datetime
import urllib.parse

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'glider.db')
PORT = 5847
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute('''
        CREATE TABLE IF NOT EXISTS aircraft (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tail_number TEXT UNIQUE NOT NULL,
            aircraft_type TEXT NOT NULL CHECK(aircraft_type IN ('单座', '双座', '教练机')),
            status TEXT NOT NULL DEFAULT '适航' CHECK(status IN ('适航', '维修中', '停飞')),
            last_maintenance_date TEXT NOT NULL
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS flight_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            applicant_nickname TEXT NOT NULL,
            applicant_phone TEXT NOT NULL,
            tail_number TEXT NOT NULL,
            plan_start TEXT NOT NULL,
            plan_end TEXT NOT NULL,
            flight_type TEXT NOT NULL CHECK(flight_type IN ('训练', '体验', '竞技')),
            status TEXT NOT NULL DEFAULT '待飞' CHECK(status IN ('待飞', '已起飞', '已完成', '已取消')),
            actual_takeoff TEXT,
            actual_landing TEXT,
            FOREIGN KEY (tail_number) REFERENCES aircraft(tail_number)
        )
    ''')
    conn.commit()
    conn.close()


def row_to_dict(row):
    if row is None:
        return None
    return dict(zip(row.keys(), row))


def rows_to_list(rows):
    return [row_to_dict(r) for r in rows]


def json_response(handler, data, status=200):
    body = json.dumps(data, ensure_ascii=False).encode('utf-8')
    handler.send_response(status)
    handler.send_header('Content-Type', 'application/json; charset=utf-8')
    handler.send_header('Content-Length', str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def read_json_body(handler):
    length = int(handler.headers.get('Content-Length', 0))
    if length == 0:
        return None
    raw = handler.rfile.read(length)
    return json.loads(raw.decode('utf-8'))


def serve_static(handler, path):
    if path == '/':
        path = '/index.html'
    full_path = os.path.join(BASE_DIR, path.lstrip('/'))
    if not os.path.isfile(full_path):
        handler.send_response(404)
        handler.end_headers()
        return
    ext = os.path.splitext(full_path)[1].lower()
    content_types = {
        '.html': 'text/html; charset=utf-8',
        '.js': 'application/javascript; charset=utf-8',
        '.css': 'text/css; charset=utf-8',
        '.png': 'image/png',
        '.jpg': 'image/jpeg',
        '.svg': 'image/svg+xml',
    }
    content_type = content_types.get(ext, 'application/octet-stream')
    with open(full_path, 'rb') as f:
        body = f.read()
    handler.send_response(200)
    handler.send_header('Content-Type', content_type)
    handler.send_header('Content-Length', str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


class GliderHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path == '/api/aircraft':
            conn = get_db()
            rows = conn.execute('SELECT * FROM aircraft ORDER BY tail_number').fetchall()
            conn.close()
            return json_response(self, rows_to_list(rows))

        if path.startswith('/api/aircraft/'):
            tail_number = urllib.parse.unquote(path.split('/api/aircraft/', 1)[1])
            conn = get_db()
            row = conn.execute('SELECT * FROM aircraft WHERE tail_number = ?', (tail_number,)).fetchone()
            conn.close()
            if not row:
                return json_response(self, {'error': '飞机不存在'}, 404)
            return json_response(self, row_to_dict(row))

        if path == '/api/flight-plans':
            conn = get_db()
            rows = conn.execute('SELECT * FROM flight_plans ORDER BY plan_start DESC').fetchall()
            conn.close()
            return json_response(self, rows_to_list(rows))

        if path == '/api/stats/flight-types':
            now = datetime.datetime.now()
            month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            month_end = (month_start + datetime.timedelta(days=32)).replace(day=1)
            conn = get_db()
            rows = conn.execute('''
                SELECT flight_type, COUNT(*) as count
                FROM flight_plans
                WHERE plan_start >= ? AND plan_start < ?
                GROUP BY flight_type
            ''', (month_start.isoformat(), month_end.isoformat())).fetchall()
            conn.close()
            result = {'训练': 0, '体验': 0, '竞技': 0}
            for r in rows:
                result[r['flight_type']] = r['count']
            return json_response(self, result)

        if path.startswith('/api/stats/aircraft/'):
            tail_number = urllib.parse.unquote(path.split('/api/stats/aircraft/', 1)[1])
            now = datetime.datetime.now()
            month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            month_end = (month_start + datetime.timedelta(days=32)).replace(day=1)
            conn = get_db()
            row = conn.execute('SELECT * FROM aircraft WHERE tail_number = ?', (tail_number,)).fetchone()
            if not row:
                conn.close()
                return json_response(self, {'error': '飞机不存在'}, 404)
            rows = conn.execute('''
                SELECT * FROM flight_plans
                WHERE tail_number = ? AND plan_start >= ? AND plan_start < ?
                AND status IN ('已起飞', '已完成')
            ''', (tail_number, month_start.isoformat(), month_end.isoformat())).fetchall()
            conn.close()
            total_minutes = 0
            for r in rows:
                if r['actual_takeoff'] and r['actual_landing']:
                    try:
                        takeoff = datetime.datetime.fromisoformat(r['actual_takeoff'])
                        landing = datetime.datetime.fromisoformat(r['actual_landing'])
                        delta = landing - takeoff
                        total_minutes += int(delta.total_seconds() // 60)
                    except (ValueError, TypeError):
                        pass
            return json_response(self, {
                'tail_number': tail_number,
                'month_flight_count': len(rows),
                'month_total_minutes': total_minutes
            })

        if path.startswith('/api/'):
            return json_response(self, {'error': 'Not Found'}, 404)

        serve_static(self, path)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body = read_json_body(self)

        if path == '/api/aircraft':
            required = ['tail_number', 'aircraft_type', 'status', 'last_maintenance_date']
            for f in required:
                if f not in body or not body[f]:
                    return json_response(self, {'error': f'缺少字段: {f}'}, 400)
            valid_types = ('单座', '双座', '教练机')
            valid_status = ('适航', '维修中', '停飞')
            if body['aircraft_type'] not in valid_types:
                return json_response(self, {'error': f'类型必须是: {valid_types}'}, 400)
            if body['status'] not in valid_status:
                return json_response(self, {'error': f'状态必须是: {valid_status}'}, 400)
            try:
                datetime.datetime.fromisoformat(body['last_maintenance_date'])
            except ValueError:
                return json_response(self, {'error': '维护日期格式错误，请用 YYYY-MM-DD'}, 400)
            conn = get_db()
            try:
                conn.execute('''
                    INSERT INTO aircraft (tail_number, aircraft_type, status, last_maintenance_date)
                    VALUES (?, ?, ?, ?)
                ''', (body['tail_number'], body['aircraft_type'], body['status'], body['last_maintenance_date']))
                conn.commit()
            except sqlite3.IntegrityError:
                conn.close()
                return json_response(self, {'error': '机号已存在'}, 400)
            conn.close()
            return json_response(self, {'ok': True}, 201)

        if path == '/api/aircraft/update':
            required = ['tail_number', 'aircraft_type', 'status', 'last_maintenance_date']
            for f in required:
                if f not in body or not body[f]:
                    return json_response(self, {'error': f'缺少字段: {f}'}, 400)
            valid_types = ('单座', '双座', '教练机')
            valid_status = ('适航', '维修中', '停飞')
            if body['aircraft_type'] not in valid_types:
                return json_response(self, {'error': f'类型必须是: {valid_types}'}, 400)
            if body['status'] not in valid_status:
                return json_response(self, {'error': f'状态必须是: {valid_status}'}, 400)
            conn = get_db()
            cur = conn.execute('''
                UPDATE aircraft SET aircraft_type=?, status=?, last_maintenance_date=?
                WHERE tail_number=?
            ''', (body['aircraft_type'], body['status'], body['last_maintenance_date'], body['tail_number']))
            conn.commit()
            conn.close()
            if cur.rowcount == 0:
                return json_response(self, {'error': '飞机不存在'}, 404)
            return json_response(self, {'ok': True})

        if path == '/api/flight-plans':
            required = ['applicant_nickname', 'applicant_phone', 'tail_number',
                        'plan_start', 'plan_end', 'flight_type']
            for f in required:
                if f not in body or not body[f]:
                    return json_response(self, {'error': f'缺少字段: {f}'}, 400)
            valid_types = ('训练', '体验', '竞技')
            if body['flight_type'] not in valid_types:
                return json_response(self, {'error': f'飞行类型必须是: {valid_types}'}, 400)
            try:
                plan_start = datetime.datetime.fromisoformat(body['plan_start'])
                plan_end = datetime.datetime.fromisoformat(body['plan_end'])
            except ValueError:
                return json_response(self, {'error': '时间格式错误，请用 YYYY-MM-DDTHH:MM'}, 400)
            if plan_end <= plan_start:
                return json_response(self, {'error': '结束时间必须晚于开始时间'}, 400)

            conn = get_db()
            conn.isolation_level = None
            cur = conn.cursor()
            try:
                cur.execute('BEGIN IMMEDIATE')
                ac = cur.execute('SELECT * FROM aircraft WHERE tail_number = ?',
                                 (body['tail_number'],)).fetchone()
                if not ac:
                    cur.execute('ROLLBACK')
                    conn.close()
                    return json_response(self, {'error': '飞机不存在'}, 404)
                if ac['status'] != '适航':
                    cur.execute('ROLLBACK')
                    conn.close()
                    return json_response(self, {'error': f'飞机当前状态为{ac["status"]}，无法申请'}, 400)

                overlaps = cur.execute('''
                    SELECT COUNT(*) as cnt FROM flight_plans
                    WHERE tail_number = ? AND status != '已取消'
                    AND ((plan_start < ? AND plan_end > ?) OR (plan_start < ? AND plan_end > ?))
                ''', (body['tail_number'], body['plan_end'], body['plan_start'],
                      body['plan_end'], body['plan_start'])).fetchone()
                if overlaps['cnt'] > 0:
                    cur.execute('ROLLBACK')
                    conn.close()
                    return json_response(self, {'error': '该飞机在此时段已有申请'}, 400)

                cur.execute('''
                    INSERT INTO flight_plans
                    (applicant_nickname, applicant_phone, tail_number, plan_start, plan_end, flight_type)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (body['applicant_nickname'], body['applicant_phone'], body['tail_number'],
                      body['plan_start'], body['plan_end'], body['flight_type']))
                cur.execute('COMMIT')
            except Exception as e:
                cur.execute('ROLLBACK')
                conn.close()
                return json_response(self, {'error': f'申请失败: {e}'}, 500)
            conn.close()
            return json_response(self, {'ok': True}, 201)

        if path.startswith('/api/flight-plans/') and path.endswith('/takeoff'):
            fp_id = int(path.split('/api/flight-plans/', 1)[1].rsplit('/takeoff', 1)[0])
            conn = get_db()
            fp = conn.execute('SELECT * FROM flight_plans WHERE id = ?', (fp_id,)).fetchone()
            if not fp:
                conn.close()
                return json_response(self, {'error': '计划不存在'}, 404)
            if fp['status'] != '待飞':
                conn.close()
                return json_response(self, {'error': f'当前状态为{fp["status"]}，无法确认起飞'}, 400)
            now = datetime.datetime.now().isoformat(timespec='minutes')
            conn.execute('''
                UPDATE flight_plans SET status='已起飞', actual_takeoff=? WHERE id=?
            ''', (now, fp_id))
            conn.commit()
            conn.close()
            return json_response(self, {'ok': True})

        if path.startswith('/api/flight-plans/') and path.endswith('/landing'):
            fp_id = int(path.split('/api/flight-plans/', 1)[1].rsplit('/landing', 1)[0])
            conn = get_db()
            fp = conn.execute('SELECT * FROM flight_plans WHERE id = ?', (fp_id,)).fetchone()
            if not fp:
                conn.close()
                return json_response(self, {'error': '计划不存在'}, 404)
            if fp['status'] != '已起飞':
                conn.close()
                return json_response(self, {'error': f'当前状态为{fp["status"]}，无法记录降落'}, 400)
            now = datetime.datetime.now().isoformat(timespec='minutes')
            conn.execute('''
                UPDATE flight_plans SET status='已完成', actual_landing=? WHERE id=?
            ''', (now, fp_id))
            conn.commit()
            conn.close()
            return json_response(self, {'ok': True})

        return json_response(self, {'error': 'Not Found'}, 404)


def main():
    init_db()
    server = http.server.HTTPServer(('127.0.0.1', PORT), GliderHandler)
    print(f'服务已启动: http://localhost:{PORT}')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\n服务已停止')
        server.server_close()


if __name__ == '__main__':
    main()
