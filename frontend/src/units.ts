export const UNITS = [
  { id: 'ap132', name: 'AP132', short: 'AP132', dueDay: 5, enelUc: '4983457', splitOnly: false },
  // splitOnly: tudo é somado e dividido, sem condomínio nem taxas por pessoa.
  { id: 'apj', name: 'Apartamento J', short: 'APJ', dueDay: 10, enelUc: '859797', splitOnly: true },
] as const;

const KEY = 'nexo_unit';

export const currentUnit = UNITS.find((u) => u.id === localStorage.getItem(KEY)) ?? UNITS[0];

/** Recarrega a página para nenhum dado de uma unidade sobrar na tela da outra. */
export function switchUnit(id: string) {
  localStorage.setItem(KEY, id);
  window.location.reload();
}
