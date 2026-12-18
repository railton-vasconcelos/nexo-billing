import { EnergyChart } from '../components/EnergyChart';
import { FileUp, Heart, Mail, Plus, RefreshCw, Save, ShoppingBag, Trash2, Zap } from 'lucide-react';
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
  const [tab, setTab] = useState<'d5' | 'en' | 'ex'>('d5');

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

  async function handleSaveAll(e: FormEvent) {
    e.preventDefault();
    if (!cycle) return;
    const energyChanged =
      energyAmount !== '' &&
      (Number(energyAmount) !== Number(cycle.energy_amount ?? Number.NaN) ||
        (energyDueDate || null) !== cycle.energy_due_date);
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
      if (energyChanged) {
        await api.updateManualEnergy(cycle.billing_month, {
          energy_amount: Number(energyAmount),
          energy_due_date: energyDueDate || null,
        });
      }
      await onReload();
      onToast('Contas do mês salvas e parcelas pendentes recalculadas.');
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Erro ao salvar as contas.', 'err');
    } finally {
      setSavingBase(false);
    }
  }

  const energyNum = Number(energyAmount) || 0;
  const monthTotal = baseSum + energyNum;
  const card = 'rounded-[18px] border border-line bg-surface p-[18px]';

  const enelLog = cycle.latest_enel_log && (
    <div className="rounded-xl bg-raised p-3 text-xs leading-relaxed">
      <div className="flex items-center justify-between gap-2">
        <StatusBadge status={cycle.latest_enel_log.status} />
        <span className="text-muted tabular-nums">{formatDateTimeBR(cycle.latest_enel_log.created_at)}</span>
      </div>
      <p className="mt-2 break-words">{cycle.latest_enel_log.reason}</p>
    </div>
  );

  const enelButtons = (small?: boolean) => (
    <div className="grid grid-cols-2 gap-2">
      <button
        type="button"
        disabled={syncingEnel}
        onClick={handleRunEnelSync}
        className={`flex items-center justify-center gap-2 rounded-[14px] border border-line bg-surface font-semibold hover:bg-raised disabled:opacity-50 cursor-pointer ${small ? 'min-h-11 text-xs' : 'min-h-12 text-[13px]'}`}
      >
        {syncingEnel ? <RefreshCw className="h-4 w-4 animate-spin" /> : <Mail className="h-4 w-4" />}
        {syncingEnel ? 'Buscando...' : 'Buscar no e-mail'}
      </button>
      <label
        className={`flex items-center justify-center gap-2 rounded-[14px] border border-line bg-surface font-semibold hover:bg-raised cursor-pointer ${small ? 'min-h-11 text-xs' : 'min-h-12 text-[13px]'}`}
      >
        <FileUp className="h-4 w-4" />
        {uploadingPdf ? 'Lendo PDF...' : 'Selecionar PDF'}
        <input type="file" accept="application/pdf,.pdf" disabled={uploadingPdf} onChange={handlePdfUpload} className="hidden" />
      </label>
    </div>
  );

  const pdfCheckbox = (
    <label className="flex items-start gap-2.5 text-xs leading-relaxed text-muted cursor-pointer">
      <input
        type="checkbox"
        checked={sendPdfToGroup}
        onChange={(e) => setSendPdfToGroup(e.target.checked)}
        className="mt-0.5 h-[18px] w-[18px] shrink-0 accent-accent"
      />
      <span>
        <span className="font-medium text-ink">Importar PDF da fatura Enel:</span> Desbloquear com CPF (5 dígitos) e
        enviar PDF no grupo WhatsApp
      </span>
    </label>
  );

  const saveButton = (label: string) => (
    <button
      type="submit"
      disabled={savingBase}
      className="flex min-h-12 w-full items-center justify-center gap-2 rounded-[14px] bg-primary px-4 text-sm font-semibold text-on-primary hover:opacity-90 disabled:opacity-60 cursor-pointer"
    >
      <Save className="h-4 w-4" />
      {savingBase ? 'Salvando...' : label}
    </button>
  );

  const extrasCard = (
    <section className={`${card} space-y-3.5`}>
      <div>
        <h2 className="flex items-center gap-2 text-base font-semibold">
          <ShoppingBag className="h-4 w-4 text-accent" />
          {currentUnit.splitOnly ? 'Compras extras' : 'Compras extras do AP'}
        </h2>
        <p className="mt-1 text-xs leading-relaxed text-muted">
          Registre itens avulsos (individual ou valor total, ex.: Mop, saco de lixo e detergente).{' '}
          {currentUnit.splitOnly
            ? 'Entram no total do mês, divididos igualmente entre as moradoras ativas.'
            : `Entram na conta do dia ${currentUnit.dueDay} divididos igualmente por todos os moradores ativos.`}
        </p>
      </div>
      {extrasSum > 0 && (
        <div className="flex items-baseline justify-between rounded-xl bg-raised px-3.5 py-3 text-[13px] tabular-nums">
          <span className="text-muted">Total extras</span>
          <span>
            <strong className="text-base">{formatBRL(extrasSum)}</strong>{' '}
            <span className="text-muted">({formatBRL(extrasSum / activeCount)}/{currentUnit.splitOnly ? 'moradora' : 'morador'})</span>
          </span>
        </div>
      )}
      <form onSubmit={handleAddExtra} className="space-y-2">
        <input
          type="text"
          required
          aria-label="Descrição"
          placeholder="Ex.: Mop, saco de lixo e detergente"
          value={extraDesc}
          onChange={(e) => setExtraDesc(e.target.value)}
          className="h-12 w-full rounded-xl border border-line bg-surface px-3.5 text-sm outline-none focus:border-accent"
        />
        <div className="flex gap-2">
          <input
            type="number"
            inputMode="decimal"
            step="0.01"
            min="0.01"
            required
            aria-label="Valor (R$)"
            placeholder="Valor (R$)"
            value={extraAmount}
            onChange={(e) => setExtraAmount(e.target.value)}
            className="h-12 min-w-0 flex-1 rounded-xl border border-line bg-surface px-3.5 text-sm tabular-nums outline-none focus:border-accent"
          />
          <button
            type="submit"
            disabled={savingExtra}
            className="flex h-12 items-center gap-1.5 rounded-xl bg-primary px-4 text-sm font-semibold text-on-primary hover:opacity-90 disabled:opacity-50 cursor-pointer"
          >
            <Plus className="h-4 w-4" />
            {savingExtra ? 'Adicionando...' : 'Adicionar'}
          </button>
        </div>
      </form>
      {cycle.extra_expenses.length > 0 && (
        <ul>
          {cycle.extra_expenses.map((exp) => (
            <li key={exp.id} className="flex min-h-[52px] items-center gap-2.5 border-b border-line last:border-b-0">
              <span className="min-w-0 flex-1 text-sm">{exp.description}</span>
              <span className="text-sm font-semibold tabular-nums">{formatBRL(exp.amount)}</span>
              <button
                type="button"
                onClick={() => handleDeleteExtra(exp.id)}
                aria-label="Remover item"
                title="Remover item"
                className="flex h-11 w-11 items-center justify-center rounded-[10px] text-muted hover:bg-bad/15 hover:text-bad cursor-pointer"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );

  /* ---------------- Apartamento J: tudo num total só ---------------- */
  if (currentUnit.splitOnly) {
    return (
      <div className="space-y-4">
        {error && <ErrorBanner message={error} onRetry={onReload} />}
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight">Contas</h1>
          <p className="mt-1 text-[13px] leading-relaxed text-muted">
            {formatMonthLabel(cycle.billing_month)} · Tudo que entra no mês vira um total só, dividido igualmente.
          </p>
        </div>

        <section className="rounded-[18px] border border-line bg-surface p-5">
          <div className="flex items-center gap-1.5 text-[13px] text-muted">
            <Heart className="h-3.5 w-3.5 fill-accent text-accent" aria-hidden="true" />
            Total do mês
          </div>
          <div className="mt-1 text-[38px] font-semibold leading-tight tracking-[-0.035em] tabular-nums">
            {formatBRL(monthTotal)}
          </div>
          <div className="mt-1.5 text-sm text-muted tabular-nums">
            <span className="font-semibold text-accent">{formatBRL(monthTotal / activeCount)}</span> por moradora ·{' '}
            {cycle.active_residents_count} ativa(s) · vence dia {currentUnit.dueDay}
          </div>
        </section>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 md:items-start">
          <div className="space-y-4">
            <section className={`${card} space-y-3`}>
              <div>
                <h2 className="text-base font-semibold">Boleto da imobiliária</h2>
                <p className="mt-1 text-xs leading-relaxed text-muted">
                  Lê aluguel, IPTU e taxas do PDF e lança na competência do boleto. Também dá pra encaminhar o PDF no
                  privado do WhatsApp do sistema.
                </p>
              </div>
              <label className="flex min-h-12 items-center justify-center gap-2 rounded-[14px] bg-primary text-sm font-semibold text-on-primary hover:opacity-90 cursor-pointer">
                <FileUp className="h-4 w-4" />
                {uploadingBoleto ? 'Lendo boleto...' : 'Enviar PDF do boleto'}
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  disabled={uploadingBoleto}
                  onChange={handleBoletoUpload}
                  className="hidden"
                />
              </label>
              <label className="flex items-start gap-2.5 text-xs leading-relaxed text-muted cursor-pointer">
                <input
                  type="checkbox"
                  checked={notifyBoleto}
                  onChange={(e) => setNotifyBoleto(e.target.checked)}
                  className="mt-0.5 h-[18px] w-[18px] shrink-0 accent-accent"
                />
                Mandar o PDF e a divisão no grupo, e o Pix (ou código de barras) no privado de quem paga
              </label>
            </section>

            <form onSubmit={handleSaveAll} className={`${card} space-y-3`}>
              <div>
                <h2 className="text-base font-semibold">Despesas do mês</h2>
                <p className="mt-1 text-xs text-muted">
                  Tudo soma num total só, dividido por {cycle.active_residents_count || 1} moradora(s).
                </p>
              </div>
              <div>
                <MoneyRow label="Aluguel" value={rent} onChange={setRent} />
                <MoneyRow label="Internet" value={internet} onChange={setInternet} />
                <MoneyRow label="IPTU" value={iptu} onChange={setIptu} />
                <MoneyRow label="Taxa de água" value={waterBill} onChange={setWaterBill} />
                <MoneyRow label="Taxa bancária" value={bankFee} onChange={setBankFee} />
                <div className="space-y-2.5 border-b border-line py-3">
                  <MoneyRow
                    label="Energia Enel"
                    hint={
                      cycle.latest_enel_log?.status === 'success'
                        ? `Capturada do e-mail${currentUnit.enelUc ? ` · UC ${currentUnit.enelUc}` : ''}`
                        : currentUnit.enelUc
                          ? `UC ${currentUnit.enelUc}`
                          : undefined
                    }
                    value={energyAmount}
                    onChange={setEnergyAmount}
                    placeholder="Ex.: 313.74"
                    required={false}
                    bare
                  />
                  <div className="flex items-center justify-between gap-3">
                    <label htmlFor="energy-due" className="text-[13px] text-muted">
                      Vencimento
                    </label>
                    <input
                      id="energy-due"
                      type="date"
                      value={energyDueDate}
                      onChange={(e) => setEnergyDueDate(e.target.value)}
                      className="h-11 w-[150px] rounded-[10px] bg-raised px-2.5 text-sm tabular-nums outline-none focus:ring-2 focus:ring-accent/30"
                    />
                  </div>
                  {enelButtons(true)}
                  {pdfCheckbox}
                  {enelLog}
                </div>
              </div>
              <div className="space-y-2 rounded-[14px] bg-raised p-3.5 text-[13px] tabular-nums">
                <div className="flex justify-between text-muted">
                  <span>Compras extras</span>
                  <span className="text-ink">{formatBRL(extrasSum)}</span>
                </div>
                <div className="flex justify-between text-muted">
                  <span>Total do mês ({cycle.active_residents_count || 0} ativas)</span>
                  <span className="text-ink">{formatBRL(monthTotal)}</span>
                </div>
                <div className="flex items-baseline justify-between border-t border-line pt-2.5 font-semibold">
                  <span>Por moradora</span>
                  <span className="text-lg text-accent">{formatBRL(monthTotal / activeCount)}</span>
                </div>
              </div>
              {saveButton('Salvar e recalcular parcelas pendentes')}
            </form>
          </div>
          <div className="space-y-4">
            {extrasCard}
            <EnergyChart refreshKey={cycle} />
          </div>
        </div>
      </div>
    );
  }

  /* ---------------- AP132: Dia 5 | Enel | Extras ---------------- */
  const tabs = [
    ['d5', `Dia ${currentUnit.dueDay}`],
    ['en', 'Enel'],
    ['ex', 'Extras'],
  ] as const;
  const hideOnMobile = (id: (typeof tabs)[number][0]) => (tab === id ? '' : 'max-md:hidden');
  const energyPer = cycle.energy_amount !== null ? Number(cycle.energy_amount) / activeCount : null;

  return (
    <div className="space-y-4">
      {error && <ErrorBanner message={error} onRetry={onReload} />}
      <div>
        <h1 className="text-[22px] font-semibold tracking-tight">Contas & Enel</h1>
        <p className="mt-1 text-[13px] leading-relaxed text-muted">
          {formatMonthLabel(cycle.billing_month)} · Ajuste as despesas fixas do dia {currentUnit.dueDay} ou importe a
          fatura de energia da Enel Ceará (via e-mail, PDF ou manual).
        </p>
      </div>

      <div className="grid grid-cols-3 divide-x divide-line rounded-2xl border border-line bg-surface tabular-nums">
        {[
          { l: `Final dia ${currentUnit.dueDay}`, v: formatBRL(previewFinal), s: 'por morador' },
          { l: 'Energia', v: energyPer === null ? '—' : formatBRL(energyPer), s: energyPer === null ? 'aguardando fatura' : 'por morador' },
          { l: 'Extras', v: formatBRL(extrasSum), s: `${formatBRL(extrasSum / activeCount)} cada` },
        ].map((k) => (
          <div key={k.l} className="min-w-0 px-3.5 py-3">
            <div className="text-[11px] text-muted">{k.l}</div>
            <div className="mt-0.5 truncate text-[15px] font-semibold tracking-tight">{k.v}</div>
            <div className="truncate text-[11px] text-muted">{k.s}</div>
          </div>
        ))}
      </div>

      <div role="tablist" aria-label="Seções" className="grid grid-cols-3 gap-1 rounded-[14px] bg-raised p-1 md:hidden">
        {tabs.map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={`min-h-11 rounded-[10px] text-[13px] font-semibold cursor-pointer ${
              tab === id ? 'bg-surface text-ink shadow-sm shadow-black/30' : 'text-muted'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 md:items-start xl:grid-cols-3">
        <form onSubmit={handleSaveBase} className={`${card} space-y-3.5 ${hideOnMobile('d5')}`}>
          <div>
            <h2 className="text-base font-semibold">Ciclo até o dia {currentUnit.dueDay}</h2>
            <p className="mt-1 text-xs leading-relaxed text-muted">
              Soma das contas base dividida por {cycle.active_residents_count || 1} morador(es), mais fundo e água
              adicionados após a divisão.
            </p>
          </div>
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted">Divididas entre todos</div>
          <div>
            <MoneyRow label="Aluguel" value={rent} onChange={setRent} />
            <MoneyRow label="Condomínio" value={condo} onChange={setCondo} />
            <MoneyRow label="Internet" value={internet} onChange={setInternet} />
            <MoneyRow label="IPTU" value={iptu} onChange={setIptu} />
          </div>
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted">Somadas por morador</div>
          <div>
            <MoneyRow label="Fundo do AP" value={fund} onChange={setFund} />
            <MoneyRow label="Água" value={water} onChange={setWater} />
          </div>
          <div className="space-y-2 rounded-[14px] bg-raised p-3.5 text-[13px] tabular-nums">
            <div className="flex justify-between text-muted">
              <span>Compras extras do AP</span>
              <span className="text-ink">{formatBRL(extrasSum)}</span>
            </div>
            <div className="flex justify-between text-muted">
              <span>Total base ({cycle.active_residents_count || 0} ativos)</span>
              <span className="text-ink">{formatBRL(baseSum)}</span>
            </div>
            <div className="flex justify-between text-muted">
              <span>Cota base por morador</span>
              <span className="text-ink">{formatBRL(previewBaseShare)}</span>
            </div>
            <div className="flex items-baseline justify-between border-t border-line pt-2.5 font-semibold">
              <span>Final dia {currentUnit.dueDay} por morador</span>
              <span className="text-lg text-accent">{formatBRL(previewFinal)}</span>
            </div>
          </div>
          {saveButton('Salvar e recalcular parcelas pendentes')}
        </form>

        <div className={`space-y-4 ${hideOnMobile('en')}`}>
          <section className={`${card} space-y-3.5`}>
            <div>
              <h2 className="flex items-center gap-2 text-base font-semibold">
                <Zap className="h-4 w-4 text-warn" />
                Energia Enel Ceará
              </h2>
              <p className="mt-1 text-xs leading-relaxed text-muted">
                Leitura automática do Gmail{currentUnit.enelUc && ` (UC ${currentUnit.enelUc})`}, upload de PDF com
                desbloqueio automático ou lançamento manual.
              </p>
            </div>
            {cycle.energy_amount !== null && (
              <div className="flex items-baseline justify-between gap-2 tabular-nums">
                <span className="text-[30px] font-semibold tracking-[-0.03em]">{formatBRL(cycle.energy_amount)}</span>
                {energyPer !== null && <span className="text-[13px] text-muted">{formatBRL(energyPer)}/morador</span>}
              </div>
            )}
            {enelLog}
            {enelButtons()}
            {pdfCheckbox}
            <form onSubmit={handleSaveEnergy} className="space-y-3 border-t border-line pt-3.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-muted">Lançamento / ajuste manual</div>
              <div className="grid grid-cols-2 gap-2">
                <label className="flex flex-col gap-1.5 text-xs text-muted">
                  Valor total da fatura (R$)
                  <input
                    type="number"
                    inputMode="decimal"
                    step="0.01"
                    min="0"
                    placeholder="Ex.: 313.74"
                    value={energyAmount}
                    onChange={(e) => setEnergyAmount(e.target.value)}
                    className="h-11 rounded-[10px] bg-raised px-3 text-[15px] font-semibold text-ink tabular-nums outline-none focus:ring-2 focus:ring-accent/30"
                  />
                </label>
                <label className="flex flex-col gap-1.5 text-xs text-muted">
                  Vencimento
                  <input
                    type="date"
                    value={energyDueDate}
                    onChange={(e) => setEnergyDueDate(e.target.value)}
                    className="h-11 rounded-[10px] bg-raised px-2.5 text-sm text-ink tabular-nums outline-none focus:ring-2 focus:ring-accent/30"
                  />
                </label>
              </div>
              {energyNum > 0 && (
                <div className="rounded-xl bg-ok/12 px-3 py-2.5 text-xs text-ok tabular-nums">
                  Rateio estimado por morador ({activeCount} ativo(s)): <strong>{formatBRL(energyNum / activeCount)}</strong>
                </div>
              )}
              <button
                type="submit"
                disabled={savingEnergy}
                className="flex min-h-12 w-full items-center justify-center gap-2 rounded-[14px] border border-line bg-raised text-sm font-semibold hover:opacity-90 disabled:opacity-60 cursor-pointer"
              >
                <Save className="h-4 w-4" />
                {savingEnergy ? 'Salvando...' : 'Salvar valor manual de energia'}
              </button>
            </form>
          </section>
          <EnergyChart refreshKey={cycle} />
        </div>

        <div className={hideOnMobile('ex')}>{extrasCard}</div>
      </div>
    </div>
  );
}

function MoneyRow({
  label,
  hint,
  value,
  onChange,
  placeholder,
  required = true,
  bare,
}: {
  label: string;
  hint?: string;
  value: string;
  onChange: (val: string) => void;
  placeholder?: string;
  required?: boolean;
  bare?: boolean;
}) {
  const id = `money-${label.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`;
  return (
    <div className={`flex min-h-[52px] items-center justify-between gap-3 ${bare ? '' : 'border-b border-line'}`}>
      <label htmlFor={id} className="flex min-w-0 flex-col text-sm">
        {label}
        {hint && <span className="text-[11px] text-ok">{hint}</span>}
      </label>
      <div className="flex h-11 w-[150px] shrink-0 items-center gap-1.5 rounded-[10px] bg-raised px-3 focus-within:ring-2 focus-within:ring-accent/30">
        <span className="text-xs text-muted">R$</span>
        <input
          id={id}
          type="number"
          inputMode="decimal"
          step="0.01"
          min="0"
          required={required}
          placeholder={placeholder}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="w-full min-w-0 bg-transparent text-right text-[15px] font-semibold tabular-nums outline-none"
        />
      </div>
    </div>
  );
}
