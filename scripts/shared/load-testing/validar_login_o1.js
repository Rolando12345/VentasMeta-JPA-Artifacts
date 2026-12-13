
import http from 'k6/http';
import { check } from 'k6';
import { Trend } from 'k6/metrics';

export const options = {
  vus: 1,
  iterations: 1,
};

// Metrica independiente para la operacion O1.
// La autenticacion no se incluye en esta metrica.
const o1Duration = new Trend('o1_duration_ms', true);

export default function () {
  const base = 'http://localhost:8080';

  // ==========================================
  // 1. OBTENER FORMULARIO Y TOKEN CSRF
  // ==========================================

  const login = http.get(`${base}/login`);

  if (login.status !== 200) {
    throw new Error(
      `No se pudo abrir login: HTTP ${login.status}`
    );
  }

  const csrf = login.body.match(
    /name="_csrf" value="([^"]+)"/
  );

  if (!csrf) {
    throw new Error('No se encontro el token CSRF');
  }

  // ==========================================
  // 2. AUTENTICACION EXPERIMENTAL
  // ==========================================

  if (!__ENV.K6_PASSWORD) {
    throw new Error(
      'La variable K6_PASSWORD no esta configurada'
    );
  }

  const auth = http.post(
    `${base}/procesar-login`,
    {
      email: 'usuario1.empresa1@example.com',
      password: __ENV.K6_PASSWORD,
      _csrf: csrf[1],
    },
    {
      redirects: 0,
    }
  );

  if (
    auth.status !== 302 ||
    (auth.headers.Location || '').includes('error')
  ) {
    throw new Error(
      `Autenticacion fallida: HTTP ${auth.status}`
    );
  }

  // ==========================================
  // 3. EJECUTAR OPERACION O1
  // ==========================================

  const response = http.get(
    `${base}/inventario`,
    {
      redirects: 0,
      tags: {
        operacion: 'O1',
      },
    }
  );

  // Registrar exclusivamente la latencia O1.
  o1Duration.add(response.timings.duration);

  // ==========================================
  // 4. IDENTIFICAR TABLA DE INVENTARIO
  // ==========================================

  const tbody = response.body.match(
    /<table\b[^>]*class="[^"]*\btable-inventario\b[^"]*"[^>]*>[\s\S]*?<tbody[^>]*>([\s\S]*?)<\/tbody>/i
  );

  // Contar filas reales de productos.
  // No incluye la cabecera de la tabla.
  const totalProductos = tbody
    ? (tbody[1].match(/<tr\b/gi) || []).length
    : 0;

  // ==========================================
  // 5. VALIDACIONES FUNCIONALES
  // ==========================================

  const validaciones = check(response, {
    'O1 HTTP 200': (r) =>
      r.status === 200,

    'O1 tabla de inventario': () =>
      tbody !== null,

    'O1 exactamente 30 productos': () =>
      totalProductos === 30,
  });

  // ==========================================
  // 6. REGISTRAR RESULTADOS
  // ==========================================

  console.log(
    `O1 HTTP: ${response.status}` +
    ` | Productos: ${totalProductos}` +
    ` | Latencia: ${response.timings.duration.toFixed(2)} ms`
  );

  if (!validaciones) {
    throw new Error(
      'La operacion O1 no supero todas las validaciones'
    );
  }
}
