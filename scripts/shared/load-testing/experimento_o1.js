
import http from 'k6/http';
import { check, fail, sleep } from 'k6';
import { Trend, Rate, Counter, Gauge } from 'k6/metrics';
import exec from 'k6/execution';

const BASE_URL = __ENV.EXP_BASE_URL || 'http://localhost:8080';

const VUS = Number(__ENV.EXP_VUS || 1);
const WARMUP = __ENV.EXP_WARMUP || '60s';
const MEASURE = __ENV.EXP_MEASURE || '120s';
const COOLDOWN = __ENV.EXP_COOLDOWN || '60s';

const VARIANT = __ENV.EXP_VARIANT || 'T1';
const REPETITION = __ENV.EXP_REPETITION || '1';

const EMAIL = 'usuario1.empresa1@example.com';

function durationSeconds(value) {
  const match = String(value).match(/^(\d+)(s|m)$/);

  if (!match) {
    throw new Error('Duracion invalida: ' + value);
  }

  return Number(match[1]) * (match[2] === 'm' ? 60 : 1);
}

function addDurations(a, b) {
  return `${durationSeconds(a) + durationSeconds(b)}s`;
}

if (!Number.isInteger(VUS) || VUS < 1) {
  throw new Error('EXP_VUS debe ser un entero positivo');
}

const o1Duration = new Trend('o1_duration_ms', true);
const o1Errors = new Rate('o1_errors');
const o1Requests = new Counter('o1_requests');
const o1Success = new Counter('o1_success');

// Marca temporal del inicio real del escenario de medicion.
const measurementStart = new Gauge(
  'o1_measurement_start_epoch_ms'
);

const requestStart = new Gauge(
  'o1_request_start_epoch_ms'
);

export const options = {
  noCookiesReset: true,

  scenarios: {
    o1_global: {
      executor: 'constant-vus',
      vus: VUS,
      duration: addDurations(
        addDurations(WARMUP, MEASURE),
        COOLDOWN
      ),
      gracefulStop: '5s',
      exec: 'globalPhase',
    },
  },

  thresholds: {
    o1_errors: ['rate==0'],
  },

  summaryTrendStats: [
    'avg',
    'min',
    'med',
    'max',
    'p(90)',
    'p(95)',
    'p(99)',
  ],
};

// Estado independiente por usuario virtual.
let authenticated = false;
let measurementStartRecorded = false;

function authenticate() {
  if (!__ENV.K6_PASSWORD) {
    fail('K6_PASSWORD no esta configurada');
  }

  const login = http.get(`${BASE_URL}/login`, {
    tags: {
      phase: 'authentication',
      operation: 'AUTH',
    },
  });

  if (login.status !== 200) {
    fail(`GET /login: HTTP ${login.status}`);
  }

  const csrf = login.body.match(
    /name="_csrf" value="([^"]+)"/
  );

  if (!csrf) {
    fail('No se encontro token CSRF');
  }

  const auth = http.post(
    `${BASE_URL}/procesar-login`,
    {
      email: EMAIL,
      password: __ENV.K6_PASSWORD,
      _csrf: csrf[1],
    },
    {
      redirects: 0,
      tags: {
        phase: 'authentication',
        operation: 'AUTH',
      },
    }
  );

  if (
    auth.status !== 302 ||
    (auth.headers.Location || '').includes('error')
  ) {
    fail(`Autenticacion fallida: HTTP ${auth.status}`);
  }

  console.log(`AUTH_REDIRECT: ${auth.headers.Location || 'SIN_LOCATION'}`);
  authenticated = true;
}

function executeO1(phase) {
  if (!authenticated) {
    authenticate();
  }

  const ahora = Date.now();
  const inicioEscenario = exec.scenario.startTime;
  const inicioMedicion =
    inicioEscenario + durationSeconds(WARMUP) * 1000;
  const finMedicion =
    inicioMedicion + durationSeconds(MEASURE) * 1000;
  const finEscenario =
    finMedicion + durationSeconds(COOLDOWN) * 1000;

  if (ahora >= finEscenario) {
    return;
  }

  phase = ahora < inicioMedicion
    ? 'warmup'
    : ahora < finMedicion
      ? 'measurement'
      : 'cooldown';

  const inicioSolicitud = Date.now();

  phase = inicioSolicitud < inicioMedicion
    ? 'warmup'
    : inicioSolicitud < finMedicion
      ? 'measurement'
      : 'cooldown';

  const tags = {
    phase: phase,
    operation: 'O1',
    variant: VARIANT,
    repetition: REPETITION,
    vu_id: String(exec.vu.idInTest),
  };

  if (phase === 'measurement') {
    if (!measurementStartRecorded) {
      measurementStart.add(inicioMedicion, tags);
      measurementStartRecorded = true;
    }

    requestStart.add(inicioSolicitud, tags);
  }

  const response = http.get(
    `${BASE_URL}/inventario`,
    {
      redirects: 0,
      tags: tags,
    }
  );

  if (response.status === 302) {
    console.log(`INVENTARIO_REDIRECT: ${response.headers.Location || 'SIN_LOCATION'}`);
  }

  const tbody = response.body.match(
    /<table\b[^>]*class="[^"]*\btable-inventario\b[^"]*"[^>]*>[\s\S]*?<tbody[^>]*>([\s\S]*?)<\/tbody>/i
  );

  const totalProductos = tbody
    ? (tbody[1].match(/<tr\b/gi) || []).length
    : 0;

  const valid = check(
    response,
    {
      'O1 HTTP 200': r => r.status === 200,
      'O1 tabla inventario': () => tbody !== null,
      'O1 exactamente 30 productos': () => totalProductos === 30,
    },
    tags
  );

  // Solo measurement genera las metricas de O1.
  if (phase === 'measurement') {
    o1Duration.add(response.timings.duration, tags);
    o1Errors.add(!valid, tags);
    o1Requests.add(1, tags);

    if (valid) {
      o1Success.add(1, tags);
    }
  }

  if (!valid) {
    if (response.status === 302 || response.status === 401) {
      authenticated = false;
    }

    sleep(1);

    fail(
      `O1 invalida: fase=${phase}, ` +
      `HTTP=${response.status}, ` +
      `productos=${totalProductos}`
    );
  }

  sleep(0.2);
}

export function globalPhase() {
  const inicio = exec.scenario.startTime;
  const ahora = Date.now();

  const warmupMs = durationSeconds(WARMUP) * 1000;
  const measureMs = durationSeconds(MEASURE) * 1000;

  const transcurrido = ahora - inicio;

  if (transcurrido < warmupMs) {
    executeO1('warmup');
    return;
  }

  if (transcurrido < warmupMs + measureMs) {


    executeO1('measurement');
    return;
  }

  executeO1('cooldown');
}