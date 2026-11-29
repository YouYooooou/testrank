const numbers = new Intl.NumberFormat('fr-FR')
export const number = (value: number) => numbers.format(value)
export function date(value: string | null, time = false) {
  if (!value) return 'Non renseignée'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return 'Date indisponible'
  return parsed.toLocaleString('fr-FR', { day: '2-digit', month: 'short', year: 'numeric', ...(time ? { hour: '2-digit', minute: '2-digit' } as const : {}) })
}
export function duration(value: number | null) {
  if (value === null) return 'Non renseignée'
  if (value < 60) return `${value.toLocaleString('fr-FR', { maximumFractionDigits: 2 })} s`
  return `${Math.floor(value / 60)} min ${(value % 60).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} s`
}
export function projectName(value: string) { return value.includes('@') ? value.slice(value.indexOf('@') + 1) : value }
export function score(value: number) { return value.toLocaleString('fr-FR', { minimumFractionDigits: 4, maximumFractionDigits: 4 }) }
