import http from 'k6/http';
import { check } from 'k6';

const BASE = __ENV.BASE_URL || 'http://api:8000';

export const options = {
  scenarios: {
    mixed: {
      executor: 'constant-arrival-rate',
      rate: 20,
      timeUnit: '1s',
      duration: '40s',
      preAllocatedVUs: 15,
      maxVUs: 40,
      exec: 'mixed',
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<1000'],
  },
};

export function setup() {
  const res = http.get(`${BASE}/receipts`);
  const body = res.json();
  const keys = body.map((item) => item.key);
  return { keys };
}

export function mixed(data) {
  const roll = Math.random();
  if (roll < 0.15) {
    const userId = Math.floor(Math.random() * 10) + 1;
    const res = http.get(`${BASE}/receipts?user_id=${userId}`, { tags: { name: 'list' } });
    check(res, { 'list ok': (r) => r.status === 200 });
    return;
  }
  if (roll < 0.2) {
    const userId = Math.floor(Math.random() * 10) + 1;
    const res = http.post(
      `${BASE}/receipts`,
      {
        user_id: String(userId),
        folder: 'load',
        file: http.file('lab5', `note-${__VU}-${__ITER}.txt`, 'text/plain'),
      },
      { tags: { name: 'upload' } },
    );
    check(res, { 'upload created': (r) => r.status === 201 });
    return;
  }
  const key = data.keys[Math.floor(Math.random() * data.keys.length)];
  const res = http.get(`${BASE}/files/${encodeURI(key)}`, { tags: { name: 'download' } });
  check(res, { 'download ok': (r) => r.status === 200 });
}
