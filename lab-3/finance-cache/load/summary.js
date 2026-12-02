import http from 'k6/http';
import { check } from 'k6';

const BASE = __ENV.BASE_URL || 'http://api:8000';
const MONTHS = ['2025-09', '2025-10', '2025-11'];

export const options = {
  scenarios: {
    cached: {
      executor: 'constant-arrival-rate',
      rate: 30,
      timeUnit: '1s',
      duration: '45s',
      preAllocatedVUs: 20,
      maxVUs: 60,
      exec: 'cached',
    },
    direct: {
      executor: 'constant-arrival-rate',
      rate: 30,
      timeUnit: '1s',
      duration: '45s',
      startTime: '50s',
      preAllocatedVUs: 20,
      maxVUs: 60,
      exec: 'direct',
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    'http_req_duration{scenario:cached}': ['p(95)<200'],
  },
};

function userId() {
  return Math.floor(Math.random() * 30) + 1;
}

function month() {
  return MONTHS[Math.floor(Math.random() * MONTHS.length)];
}

export function cached() {
  const user = userId();
  const period = month();
  if (Math.random() < 0.08) {
    const payload = JSON.stringify({
      user_id: user,
      category_id: Math.floor(Math.random() * 8) + 1,
      amount: Math.floor(Math.random() * 2000) + 100,
      spent_on: `${period}-15`,
    });
    const res = http.post(`${BASE}/api/expenses`, payload, {
      headers: { 'Content-Type': 'application/json' },
      tags: { name: 'expense' },
    });
    check(res, { 'expense created': (r) => r.status === 201 });
    return;
  }

  const res = http.get(`${BASE}/api/users/${user}/summary?month=${period}`, {
    tags: { name: 'summary' },
  });
  const cacheHeader = res.headers['X-Cache'] || res.headers['x-cache'] || '';
  check(res, {
    'summary ok': (r) => r.status === 200,
    'cache header': () => ['HIT', 'MISS', 'WAIT_HIT', 'BYPASS'].includes(cacheHeader),
  });
}

export function direct() {
  const res = http.get(
    `${BASE}/api/users/${userId()}/summary?month=${month()}&cache=false`,
    { tags: { name: 'summary-bypass' } },
  );
  const cacheHeader = res.headers['X-Cache'] || res.headers['x-cache'] || '';
  check(res, {
    'bypass ok': (r) => r.status === 200,
    'bypass header': () => cacheHeader === 'BYPASS',
  });
}
