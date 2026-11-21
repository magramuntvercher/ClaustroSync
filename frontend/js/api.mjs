export async function request(path, payload, fetcher = fetch) {
  const response = await fetcher(path, payload === undefined ? {} : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(response.status === 422
      ? 'Algunos datos tienen un formato incorrecto. Revisa la configuración.'
      : 'No se pudo completar la operación. Inténtalo de nuevo.');
  }
  return response.json();
}

export function loadConfiguration(fetcher = fetch) {
  return request('/configuration', undefined, fetcher);
}
