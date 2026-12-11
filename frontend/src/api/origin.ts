export function loopbackOrigin(origin: string): string {
  const url = new URL(origin)
  if (
    !['http:', 'https:'].includes(url.protocol) ||
    !['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname) ||
    url.pathname !== '/' ||
    url.search ||
    url.hash ||
    url.username ||
    url.password
  ) {
    throw new TypeError(
      'The BarBuddy API origin must be a loopback HTTP(S) origin.',
    )
  }
  return url.origin
}
