import { EnergyChart } from '../components/EnergyChart';
import { FileUp, Mail, Plus, ReceiptText, RefreshCw, Save, ShoppingBag, Trash2, Zap } from 'lucide-react';
import { useEffect, useState, type ChangeEvent, type FormEvent } from 'react';
import { api, ApiError, formatBRL, formatDateTimeBR, formatMonthLabel } from '../api/client';
import { ErrorBanner, LoadingSkeleton } from '../components/FeedbackStates';
import { StatusBadge } from '../components/StatusBadge';
import type { CycleSummary } from '../types';
import { currentUnit } from '../units';

export function CycleConfigPage({
  cycle,
  loading,
  error,
  onReload,
  onToast,
}: {
  cycle: CycleSummary | null;
  loading: boolean;
  error: string | null;
  onReload: () => Promise<void>;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}) {
  const [condo, setCondo] = useState('600.00');
  const [internet, setInternet] = useState('100.00');
  const [iptu, setIptu] = useState('107.81');
  const [waterBill, setWaterBill] = useState('0.00');
  const [bankFee, setBankFee] = useState('0.00');
  const [rent, setRent] = useState('1400.00');
  const [fund, setFund] = useState('10.00');
  const [water, setWater] = useState('7.00');
  const [savingBase, setSavingBase] = useState(false);

  const [energyAmount, setEnergyAmount] = useState('');
  const [energyDueDate, setEnergyDueDate] = useState('');
  const [savingEnergy, setSavingEnergy] = useState(false);
  const [syncingEnel, setSyncingEnel] = useState(false);
  const [uploadingPdf, setUploadingPdf] = useState(false);
  const [sendPdfToGroup, setSendPdfToGroup] = useState(true);
  const [uploadingBoleto, setUploadingBoleto] = useState(false);
  const [notifyBoleto, setNotifyBoleto] = useState(true);
  const [extraDesc, setExtraDesc] = useState('');
  const [extraAmount, setExtraAmount] = useState('');
  const [savingExtra, setSavingExtra] = useState(false);

  useEffect(() => {
    if (!cycle) return;
    setCondo(cycle.condo_amount);
    setInternet(cycle.internet_amount);
    setIptu(cycle.iptu_amount);
    setWaterBill(cycle.water_bill_amount);
    setBankFee(cycle.bank_fee_amount);
    setRent(cycle.rent_amount);
    setFund(cycle.apartment_fund_fee);
    setWater(cycle.water_fee);
    setEnergyAmount(cycle.energy_amount ?? '');
    setEnergyDueDate(cycle.energy_due_date ?? `${cycle.billing_month}-10`);
  }, [cycle]);

  if (loading && !cycle) return <LoadingSkeleton rows={4} />;
  if (error && !cycle) return <ErrorBanner message={error} onRetry={onReload} />;
  if (!cycle) return null;

  const extrasSum = Number(cycle.extra_expenses_total) || 0;
  const baseSum =
    (Number(condo) || 0) +
    (Number(internet) || 0) +
    (Number(iptu) || 0) +
    (Number(waterBill) || 0) +
    (Number(bankFee) || 0) +
    (Number(rent) || 0) +
    extrasSum;
  const activeCount = Math.max(1, cycle.active_residents_count);
  const previewBaseShare = Math.round((baseSum / activeCount) * 100) / 100;
  const previewFinal = previewBaseShare + (Number(fund) || 0) + (Number(water) || 0);

  async function handleSaveBase(e: FormEvent) {
    e.preventDefault();
    if (!cycle) return;
    setSavingBase(true);
    try {
      await api.updateCycleBase(cycle.billing_month, {
        condo_amount: Number(condo),
        internet_amount: Number(internet),
        iptu_amount: Number(iptu),
        water_bill_amount: Number(waterBill),
        bank_fee_amount: Number(bankFee),
        rent_amount: Number(rent),
        apartment_fund_fee: Number(fund),
        water_fee: Number(water),
      });
      await onReload();
      onToast('Valores base atualizados e parcelas pendentes recalculadas.');
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Erro ao salvar valores base.', 'err');
    } finally {
      setSavingBase(false);
    }
  }

  async function handleSaveEnergy(e: FormEvent) {
    e.preventDefault();
    if (!cycle) return;
    if (!energyAmount || Number(energyAmount) < 0) {
      onToast('Informe um valor válido para a conta de energia.', 'err');
      return;
    }
    setSavingEnergy(true);
    try {
      await api.updateManualEnergy(cycle.billing_month, {
        energy_amount: Number(energyAmount),
        energy_due_date: energyDueDate || null,
      });
      await onReload();
      onToast('Energia lançada manualmente e rateada entre os moradores ativos.');
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Erro ao salvar energia.', 'err');
    } finally {
      setSavingEnergy(false);
    }
  }

  async function handleRunEnelSync() {
    if (!cycle) return;
    setSyncingEnel(true);
    try {
      const log = await api.triggerEnelSync(cycle.billing_month, false);
      await onReload();
      onToast(log.reason, log.status === 'success' ? 'ok' : 'err');
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Falha ao buscar fatura no e-mail.', 'err');
    } finally {
      setSyncingEnel(false);
    }
  }

  async function handlePdfUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || !cycle) return;
    setUploadingPdf(true);
    try {
      const log = await api.uploadEnelPdf(cycle.billing_month, file, sendPdfToGroup);
      await onReload();
      onToast(log.reason, log.status === 'success' ? 'ok' : 'err');
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Falha ao processar PDF da Enel.', 'err');
    } finally {
      setUploadingPdf(false);
    }
  }

  async function handleBoletoUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setUploadingBoleto(true);
    try {
      const res = await api.uploadRentBoleto(file, notifyBoleto);
      await onReload();
      onToast(res.reason);
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Falha ao ler o boleto.', 'err');
    } finally {
      setUploadingBoleto(false);
    }
  }

  async function handleAddExtra(e: FormEvent) {
    e.preventDefault();
    if (!cycle) return;
    if (!extraDesc.trim() || !extraAmount || Number(extraAmount) <= 0) {
      onToast('Informe a descrição e um valor maior que zero.', 'err');
      return;
    }
    setSavingExtra(true);
    try {
      await api.addExtraExpense(cycle.billing_month, {
        description: extraDesc.trim(),
        amount: Number(extraAmount),
      });
      setExtraDesc('');
      setExtraAmount('');
      await onReload();
      onToast('Compra extra adicionada e rateada entre os moradores.');
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Erro ao adicionar compra extra.', 'err');
    } finally {
      setSavingExtra(false);
    }
  }

  async function handleDeleteExtra(expenseId: number) {
    if (!cycle) return;
    try {
      await api.deleteExtraExpense(cycle.billing_month, expenseId);
      await onReload();
      onToast('Compra extra removida do rateio.');
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Erro ao remover compra extra.', 'err');
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-white sm:text-2xl">
          Contas & Enel — {formatMonthLabel(cycle.billing_month)}
        </h1>
        <p className="mt-1 text-sm text-[#94A3B8]">
          Ajuste as despesas fixas do dia {currentUnit.dueDay} ou importe a fatura de energia da Enel Ceará (via e-mail,
          PDF ou manual).
        </p>
      </div>

      {currentUnit.splitOnly && (
        <section className="rounded-2xl border border-[#1F2937] bg-[#121821] p-4 space-y-3 sm:p-5">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                <ReceiptText className="h-4 w-4 text-sky-400" />
                Boleto da imobiliária
              </h2>
              <p className="mt-1 text-xs text-[#94A3B8]">
                Lê aluguel, IPTU e taxas do PDF e lança na competência do boleto. Também dá pra
                encaminhar o PDF no privado do WhatsApp do sistema.
              </p>
            </div>
            <label className="inline-flex min-h-11 w-full shrink-0 items-center justify-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-1.5 text-sm font-semibold text-white hover:bg-emerald-500 transition-colors cursor-pointer sm:min-h-0 sm:w-auto sm:text-xs">
              <FileUp className="h-3.5 w-3.5" />
              {uploadingBoleto ? 'Lendo boleto...' : 'Enviar PDF do boleto'}
              <input
                type="file"
                accept="application/pdf,.pdf"
                disabled={uploadingBoleto}
                onChange={handleBoletoUpload}
                className="hidden"
              />
            </label>
          </div>
          <label className="flex items-start gap-2.5 text-xs leading-relaxed text-[#94A3B8] cursor-pointer">
            <input
              type="checkbox"
              checked={notifyBoleto}
              onChange={(e) => setNotifyBoleto(e.target.checked)}
              className="mt-0.5 h-4 w-4 shrink-0 rounded border-[#334155] accent-emerald-500"
            />
            Mandar o PDF e a divisão no grupo, e o Pix (ou código de barras) no privado de quem paga
          </label>
        </section>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Base Values Form */}
        <form
          onSubmit={handleSaveBase}
          className="rounded-2xl border border-[#1F2937] bg-[#121821] p-4 space-y-5 sm:p-5"
        >
          <div>
            <h2 className="text-base font-semibold text-white">Ciclo até o dia {currentUnit.dueDay}</h2>
            <p className="mt-1 text-xs text-[#94A3B8]">
              Soma das contas base dividida por {cycle.active_residents_count || 1} morador(es)
              {currentUnit.splitOnly ? '.' : ', mais fundo e água adicionados após a divisão.'}
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <MoneyInput label="Aluguel (R$)" value={rent} onChange={setRent} />
            {!currentUnit.splitOnly && <MoneyInput label="Condomínio (R$)" value={condo} onChange={setCondo} />}
            <MoneyInput label="Internet (R$)" value={internet} onChange={setInternet} />
            <MoneyInput label="IPTU (R$)" value={iptu} onChange={setIptu} />
            {currentUnit.splitOnly && (
              <>
                <MoneyInput label="Taxa de água (R$)" value={waterBill} onChange={setWaterBill} />
                <MoneyInput label="Taxa bancária (R$)" value={bankFee} onChange={setBankFee} />
              </>
            )}
            {!currentUnit.splitOnly && (
              <>
                <MoneyInput label="Fundo do AP" value={fund} onChange={setFund} />
                <MoneyInput label="Água" value={water} onChange={setWater} />
              </>
            )}
          </div>

          <div className="rounded-xl border border-[#222E3E] bg-[#0F141C] p-4 text-xs text-[#94A3B8] space-y-1.5 tabular-nums">
            <div className="flex justify-between">
              <span>Compras extras do AP</span>
              <span className="font-medium text-[#E2E8F0]">{formatBRL(extrasSum)}</span>
            </div>
            <div className="flex justify-between">
              <span>Total base ({cycle.active_residents_count || 0} ativos)</span>
              <span className="font-medium text-[#E2E8F0]">{formatBRL(baseSum)}</span>
            </div>
            <div className="flex justify-between">
              <span>Cota base por morador</span>
              <span className="font-medium text-[#E2E8F0]">{formatBRL(previewBaseShare)}</span>
            </div>
            <div className="flex justify-between border-t border-[#1F2937] pt-2 text-sm font-bold text-white">
              <span>Final dia {currentUnit.dueDay} por morador</span>
              <span className="text-emerald-400">{formatBRL(previewFinal)}</span>
            </div>
          </div>

          <button
            type="submit"
            disabled={savingBase}
            className="inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-60 transition-colors cursor-pointer"
          >
            <Save className="h-4 w-4" />
            {savingBase ? 'Salvando...' : 'Salvar e recalcular parcelas pendentes'}
          </button>
        </form>

        {/* Enel Digital Invoice Panel */}
        <div className="rounded-2xl border border-[#1F2937] bg-[#121821] p-4 space-y-5 sm:p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                <Zap className="h-4 w-4 text-amber-400" />
                Energia Enel Ceará
              </h2>
              <p className="mt-1 text-xs text-[#94A3B8]">
                Leitura automática do Gmail{currentUnit.enelUc && ` (UC ${currentUnit.enelUc})`}, upload de PDF com desbloqueio automático ou
                lançamento manual.
              </p>
            </div>
            <button
              type="button"
              disabled={syncingEnel}
              onClick={handleRunEnelSync}
              className="inline-flex min-h-11 w-full shrink-0 items-center justify-center gap-1.5 rounded-xl border border-[#263244] bg-[#171F2B] px-3.5 py-2 text-sm sm:min-h-0 sm:w-auto sm:text-xs font-semibold text-white hover:bg-[#1E293B] disabled:opacity-50 transition-colors cursor-pointer"
            >
              {syncingEnel ? (
                <RefreshCw className="h-3.5 w-3.5 animate-spin text-emerald-400" />
              ) : (
                <Mail className="h-3.5 w-3.5 text-emerald-400" />
              )}
              {syncingEnel ? 'Buscando...' : 'Buscar no e-mail'}
            </button>
          </div>

          {/* Upload PDF da Fatura Enel */}
          <div className="rounded-xl border border-dashed border-[#2C3E55] bg-[#151E2A] p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-semibold text-white">Importar PDF da fatura Enel</div>
              <label className="inline-flex min-h-11 w-full items-center justify-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-1.5 text-sm font-semibold text-white hover:bg-emerald-500 transition-colors cursor-pointer sm:min-h-0 sm:w-auto sm:text-xs">
                <FileUp className="h-3.5 w-3.5" />
                {uploadingPdf ? 'Lendo PDF...' : 'Selecionar PDF'}
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  disabled={uploadingPdf}
                  onChange={handlePdfUpload}
                  className="hidden"
                />
              </label>
            </div>
            <label className="flex items-start gap-2.5 text-xs leading-relaxed text-[#94A3B8] cursor-pointer">
              <input
                type="checkbox"
                checked={sendPdfToGroup}
                onChange={(e) => setSendPdfToGroup(e.target.checked)}
                className="mt-0.5 h-4 w-4 shrink-0 rounded border-[#334155] accent-emerald-500"
              />
              Desbloquear com CPF (5 dígitos) e enviar PDF no grupo WhatsApp
            </label>
          </div>

          {cycle.latest_enel_log && (
            <div className="rounded-xl border border-[#222E3E] bg-[#0F141C] p-3.5 text-xs space-y-2">
              <div className="flex items-center justify-between gap-2">
                <StatusBadge status={cycle.latest_enel_log.status} />
                <span className="text-[#8496AD] tabular-nums">
                  {formatDateTimeBR(cycle.latest_enel_log.created_at)}
                </span>
              </div>
              <p className="break-words text-[#CBD5E1] leading-relaxed">{cycle.latest_enel_log.reason}</p>
            </div>
          )}

          <form onSubmit={handleSaveEnergy} className="space-y-3.5 border-t border-[#1F2937] pt-4">
            <div className="text-xs font-semibold text-white">Lançamento / ajuste manual</div>
            <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
              <MoneyInput
                label="Valor total da fatura (R$)"
                value={energyAmount}
                onChange={setEnergyAmount}
                placeholder="Ex.: 313.74"
              />
              <div>
                <label className="block text-xs font-medium text-[#CBD5E1]">Vencimento</label>
                <input
                  type="date"
                  value={energyDueDate}
                  onChange={(e) => setEnergyDueDate(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border border-[#263244] bg-[#0E131B] px-3 py-2 text-sm text-white tabular-nums outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-500/20"
                />
              </div>
            </div>

            {energyAmount && Number(energyAmount) > 0 && (
              <div className="rounded-xl border border-emerald-500/25 bg-emerald-500/10 px-3.5 py-2.5 text-xs text-emerald-200 tabular-nums">
                Rateio estimado por morador ({activeCount} ativo(s)):{' '}
                <strong className="text-emerald-300">
                  {formatBRL(Number(energyAmount) / activeCount)}
                </strong>
              </div>
            )}

            <button
              type="submit"
              disabled={savingEnergy}
              className="inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl border border-[#2A394E] bg-[#192331] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#223044] disabled:opacity-60 transition-colors cursor-pointer"
            >
              <Save className="h-4 w-4" />
              {savingEnergy ? 'Salvando...' : 'Salvar valor manual de energia'}
            </button>
          </form>
        </div>
      </div>

      {/* Compras extras do AP (divididas igualmente entre todos os ativos) */}
      <section className="rounded-2xl border border-[#1F2937] bg-[#121821] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-white">
              <ShoppingBag className="h-4 w-4 text-sky-400" />
              Compras extras do AP
            </h2>
            <p className="mt-1 text-xs text-[#94A3B8]">
              Registre itens avulsos (individual ou valor total, ex.: Mop, saco de lixo e detergente).
              Entram na conta do dia {currentUnit.dueDay} divididos igualmente por todos os moradores ativos.
            </p>
          </div>
          {extrasSum > 0 && (
            <span className="rounded-xl border border-sky-500/30 bg-sky-500/10 px-3 py-1.5 text-xs font-semibold text-sky-300 tabular-nums">
              Total extras: {formatBRL(extrasSum)} ({formatBRL(extrasSum / activeCount)}/morador)
            </span>
          )}
        </div>

        <form onSubmit={handleAddExtra} className="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_160px_auto]">
          <input
            type="text"
            required
            placeholder="Ex.: Mop, saco de lixo e detergente"
            value={extraDesc}
            onChange={(e) => setExtraDesc(e.target.value)}
            className="rounded-xl border border-[#263244] bg-[#0E131B] px-3.5 py-2 text-sm text-white outline-none focus:border-emerald-500"
          />
          <input
            type="number"
            inputMode="decimal"
            step="0.01"
            min="0.01"
            required
            placeholder="Valor (R$)"
            value={extraAmount}
            onChange={(e) => setExtraAmount(e.target.value)}
            className="rounded-xl border border-[#263244] bg-[#0E131B] px-3.5 py-2 text-sm text-white tabular-nums outline-none focus:border-emerald-500"
          />
          <button
            type="submit"
            disabled={savingExtra}
            className="inline-flex min-h-11 items-center justify-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold sm:min-h-0 text-white hover:bg-emerald-500 disabled:opacity-50 transition-colors cursor-pointer"
          >
            <Plus className="h-4 w-4" />
            {savingExtra ? 'Adicionando...' : 'Adicionar'}
          </button>
        </form>

        {cycle.extra_expenses.length > 0 && (
          <div className="divide-y divide-[#1F2937] rounded-xl border border-[#222E3E] bg-[#0F141C]">
            {cycle.extra_expenses.map((exp) => (
              <div
                key={exp.id}
                className="flex items-center justify-between gap-3 px-4 py-2.5 text-xs"
              >
                <span className="font-medium text-[#E2E8F0]">{exp.description}</span>
                <div className="flex items-center gap-3">
                  <span className="font-semibold text-white tabular-nums">
                    {formatBRL(exp.amount)}
                  </span>
                  <button
                    type="button"
                    onClick={() => handleDeleteExtra(exp.id)}
                    className="rounded-lg p-2.5 text-[#94A3B8] hover:bg-rose-500/15 hover:text-rose-300 transition-colors cursor-pointer"
                    title="Remover item"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <EnergyChart refreshKey={cycle} />
    </div>
  );
}

function MoneyInput({
  label,
  value,
  onChange,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (val: string) => void;
  placeholder?: string;
}) {
  return (
    <div>
      <label className="block text-xs font-medium text-[#CBD5E1]">{label}</label>
      <input
        type="number"
        inputMode="decimal"
        step="0.01"
        min="0"
        required
        placeholder={placeholder}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1.5 w-full rounded-xl border border-[#263244] bg-[#0E131B] px-3 py-2 text-sm text-white tabular-nums outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-500/20"
      />
    </div>
  );
}
