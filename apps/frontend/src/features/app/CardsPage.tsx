import { useCallback, useEffect, useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { SelectField } from "@/components/ui/SelectField";
import { TextField } from "@/components/ui/TextField";
import {
  ApiError,
  getCardPurchases,
  getCards,
  issueCard,
  setCardDailyLimit,
  setCardFrozen,
  setCardOnlinePurchases,
  simulatePurchase,
  type Card,
  type CardPurchase,
} from "@/lib/api";
import { currencyName, formatDateTime, formatMoney, isValidAmount, maskAccount } from "@/lib/money";
import { useAccounts } from "./useAccounts";
import { VirtualCard } from "./VirtualCard";

const errorText = (err: unknown, fallback: string) => (err instanceof ApiError ? err.message : fallback);

/** HU15: tarjeta de débito virtual (congelar/descongelar y límite diario de consumo). */
export function CardsPage() {
  const { accounts, error: accountsError } = useAccounts();
  const [cards, setCards] = useState<Card[] | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const loadCards = useCallback(
    () =>
      getCards()
        .then(({ cards }) => {
          setCards(cards);
          setSelectedId((current) =>
            cards.some((c) => c.id === current) ? current : (cards[0]?.id ?? null),
          );
        })
        .catch(() => setLoadError("No se pudieron cargar tus tarjetas.")),
    [],
  );

  useEffect(() => {
    loadCards();
  }, [loadCards]);

  const replaceCard = (updated: Card) =>
    setCards((list) => list?.map((c) => (c.id === updated.id ? updated : c)) ?? null);

  const card = cards?.find((c) => c.id === selectedId) ?? null;
  const accountsWithoutCard =
    accounts?.filter(
      (a) => a.status === "active" && !cards?.some((c) => c.account_number === a.number),
    ) ?? [];
  const error = loadError ?? accountsError;

  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="text-2xl font-bold text-white">Tarjeta de débito virtual</h1>
      <p className="mt-1 text-sm text-white/60">
        Úsala para comprar con el saldo de tu cuenta. Congélala o ajusta tu límite diario cuando quieras.
      </p>

      {error && (
        <div className="mt-6">
          <Alert tone="error">{error}</Alert>
        </div>
      )}
      {!error && (cards === null || accounts === null) && <p className="mt-6 text-white/60">Cargando…</p>}

      {cards && cards.length > 1 && (
        <div className="mt-6 flex flex-wrap gap-2" role="group" aria-label="Elige una tarjeta">
          {cards.map((c) => (
            <button
              key={c.id}
              type="button"
              aria-pressed={c.id === selectedId}
              onClick={() => setSelectedId(c.id)}
              className={
                "rounded-full border px-3 py-1.5 text-sm transition " +
                (c.id === selectedId
                  ? "border-cyan/50 bg-cyan/15 text-cyan"
                  : "border-white/15 text-white/70 hover:text-white")
              }
            >
              ****{c.last4} · {currencyName(c.currency)}
            </button>
          ))}
        </div>
      )}

      {card && <CardDetail key={card.id} card={card} onChange={replaceCard} />}

      {cards && accounts && accountsWithoutCard.length > 0 && (
        <IssueCardPanel
          accounts={accountsWithoutCard}
          first={cards.length === 0}
          onIssued={async (issued) => {
            await loadCards();
            setSelectedId(issued.id);
          }}
        />
      )}
      {cards && accounts && cards.length === 0 && accountsWithoutCard.length === 0 && (
        <p className="mt-6 text-sm text-white/60">Abre una cuenta de ahorro para solicitar tu tarjeta.</p>
      )}
    </div>
  );
}

function CardDetail({ card, onChange }: { card: Card; onChange: (card: Card) => void }) {
  const [purchases, setPurchases] = useState<CardPurchase[] | null>(null);

  const loadPurchases = useCallback(
    () =>
      getCardPurchases(card.id)
        .then(({ purchases }) => setPurchases(purchases))
        .catch(() => setPurchases([])),
    [card.id],
  );

  useEffect(() => {
    loadPurchases();
  }, [loadPurchases]);

  const usable = card.status === "active" || card.status === "frozen";

  return (
    <>
      <div className="mt-6 grid items-start gap-6 md:grid-cols-[minmax(0,24rem)_1fr]">
        <VirtualCard card={card} />
        <div className="flex flex-col gap-4">
          <FreezePanel card={card} disabled={!usable} onChange={onChange} />
          <OnlinePurchasesPanel card={card} disabled={!usable} onChange={onChange} />
          <p className="text-xs text-white/50">
            Asociada a tu cuenta {maskAccount(card.account_number)}. Los consumos se descuentan de su saldo.
          </p>
        </div>
      </div>

      <DailyLimitPanel card={card} disabled={!usable} onChange={onChange} />
      {usable && (
        <PurchaseSimulator
          card={card}
          onDone={async () => {
            await loadPurchases();
            onChange((await getCards()).cards.find((c) => c.id === card.id) ?? card);
          }}
        />
      )}
      <PurchaseList purchases={purchases} />
    </>
  );
}

function FreezePanel({
  card,
  disabled,
  onChange,
}: {
  card: Card;
  disabled: boolean;
  onChange: (card: Card) => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function apply(frozen: boolean) {
    setSending(true);
    setError(null);
    try {
      onChange(await setCardFrozen(card.id, frozen));
      setNotice(
        frozen
          ? "Tu tarjeta está congelada. Rechazaremos cualquier compra hasta que la descongeles."
          : "Tu tarjeta está activa otra vez.",
      );
      setConfirming(false);
    } catch (err) {
      setError(errorText(err, "No se pudo cambiar el estado de la tarjeta."));
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="rounded-2xl border border-white/10 bg-white/[0.03] p-5">
      <h2 className="text-lg font-semibold text-white">
        {card.frozen ? "Tarjeta congelada" : "Congelar tarjeta"}
      </h2>
      <p className="mt-1 text-sm text-white/60">
        {card.frozen
          ? "Mientras esté congelada, cualquier compra será rechazada."
          : "Si no la encuentras o sospechas de un uso indebido, congélala al instante."}
      </p>
      {notice && (
        <div className="mt-3">
          <Alert tone="success">{notice}</Alert>
        </div>
      )}
      {error && (
        <div className="mt-3">
          <Alert tone="error">{error}</Alert>
        </div>
      )}
      <div className="mt-4 flex flex-wrap gap-3">
        {card.frozen ? (
          <Button onClick={() => apply(false)} disabled={disabled || sending}>
            {sending ? "Descongelando…" : "Descongelar tarjeta"}
          </Button>
        ) : (
          <Button
            variant="secondary"
            onClick={() => {
              setNotice(null);
              setConfirming(true);
            }}
            disabled={disabled || sending}
          >
            Congelar tarjeta
          </Button>
        )}
      </div>

      {confirming && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/70 p-4">
          <div
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="freeze-title"
            aria-describedby="freeze-desc"
            className="w-full max-w-sm rounded-2xl border border-white/15 bg-charcoal p-6"
          >
            <h2 id="freeze-title" className="text-lg font-bold text-white">
              ¿Congelar tu tarjeta ****{card.last4}?
            </h2>
            <p id="freeze-desc" className="mt-2 text-sm text-white/70">
              Rechazaremos todas las compras hasta que la descongeles. Puedes hacerlo cuando quieras.
            </p>
            <div className="mt-5 flex flex-wrap gap-3">
              <Button onClick={() => apply(true)} disabled={sending} autoFocus>
                {sending ? "Congelando…" : "Sí, congelar"}
              </Button>
              <Button variant="ghost" onClick={() => setConfirming(false)} disabled={sending}>
                Cancelar
              </Button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

/** HU16: interruptor de compras por internet. No afecta las compras presenciales. */
function OnlinePurchasesPanel({
  card,
  disabled,
  onChange,
}: {
  card: Card;
  disabled: boolean;
  onChange: (card: Card) => void;
}) {
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const enabled = card.online_purchases_enabled;

  async function toggle() {
    setSending(true);
    setError(null);
    try {
      onChange(await setCardOnlinePurchases(card.id, !enabled));
    } catch (err) {
      setError(errorText(err, "No se pudo cambiar la configuración."));
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="rounded-2xl border border-white/10 bg-white/[0.03] p-5">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 id="online-title" className="text-lg font-semibold text-white">
            Compras por internet
          </h2>
          <p id="online-desc" className="mt-1 text-sm text-white/60">
            {enabled
              ? "Activadas. Desactívalas si no compras en línea para reducir el riesgo de fraude."
              : "Desactivadas: rechazaremos toda compra en línea. Las compras presenciales siguen funcionando."}
          </p>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={enabled}
          aria-labelledby="online-title"
          aria-describedby="online-desc"
          onClick={toggle}
          disabled={disabled || sending}
          className={
            "relative mt-1 inline-flex h-7 w-12 shrink-0 items-center rounded-full border transition " +
            "disabled:cursor-not-allowed disabled:opacity-50 " +
            (enabled ? "border-cyan bg-cyan" : "border-white/25 bg-white/10")
          }
        >
          <span
            aria-hidden
            className={
              "inline-block h-5 w-5 rounded-full shadow transition-transform " +
              (enabled ? "translate-x-6 bg-ink" : "translate-x-1 bg-white/80")
            }
          />
        </button>
      </div>
      {error && (
        <div className="mt-3">
          <Alert tone="error">{error}</Alert>
        </div>
      )}
    </section>
  );
}

function DailyLimitPanel({
  card,
  disabled,
  onChange,
}: {
  card: Card;
  disabled: boolean;
  onChange: (card: Card) => void;
}) {
  const [value, setValue] = useState(card.daily_limit);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const limit = Number(card.daily_limit);
  const spent = Number(card.spent_today);
  const percent = limit > 0 ? Math.min(100, (spent / limit) * 100) : 100;
  const invalid =
    value !== "" && (!/^\d+(\.\d{1,2})?$/.test(value) || Number(value) > Number(card.max_daily_limit));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (invalid || value === "") return;
    setSending(true);
    setError(null);
    setSaved(false);
    try {
      const updated = await setCardDailyLimit(card.id, value);
      onChange(updated);
      setValue(updated.daily_limit);
      setSaved(true);
    } catch (err) {
      setError(errorText(err, "No se pudo guardar el límite."));
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="mt-6 rounded-2xl border border-white/10 bg-white/[0.03] p-5">
      <h2 className="text-lg font-semibold text-white">Límite diario de consumo</h2>
      <p className="mt-1 text-sm text-white/60">
        Las compras que superen lo que te queda del día serán rechazadas automáticamente.
      </p>

      <div className="mt-4">
        <div className="flex flex-wrap justify-between gap-2 text-sm">
          <span className="text-white/70">
            Consumido hoy: <strong className="text-white">{formatMoney(card.spent_today, card.currency)}</strong>
          </span>
          <span className="text-white/70">
            Disponible: <strong className="text-cyan">{formatMoney(card.available_today, card.currency)}</strong>
          </span>
        </div>
        <div
          className="mt-2 h-2 overflow-hidden rounded-full bg-white/10"
          role="progressbar"
          aria-label="Límite diario consumido"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(percent)}
        >
          <div className="h-full rounded-full bg-cyan transition-all" style={{ width: `${percent}%` }} />
        </div>
      </div>

      <form className="mt-5 flex flex-col gap-4 sm:flex-row sm:items-start" onSubmit={submit}>
        <div className="sm:w-64">
          <TextField
            label={`Nuevo límite diario (${card.currency})`}
            inputMode="decimal"
            value={value}
            onChange={(e) => {
              setSaved(false);
              setValue(e.target.value.replace(",", "."));
            }}
            error={invalid ? `Ingresa un monto entre 0 y ${formatMoney(card.max_daily_limit, card.currency)}.` : null}
            hint={`Máximo ${formatMoney(card.max_daily_limit, card.currency)}. Con 0 no se aprueba ninguna compra.`}
            disabled={disabled}
          />
        </div>
        <Button
          type="submit"
          className="sm:mt-7"
          disabled={disabled || sending || invalid || value === "" || Number(value) === limit}
        >
          {sending ? "Guardando…" : "Guardar límite"}
        </Button>
      </form>
      {saved && (
        <div className="mt-3">
          <Alert tone="success">
            Tu nuevo límite diario es {formatMoney(card.daily_limit, card.currency)}.
          </Alert>
        </div>
      )}
      {error && (
        <div className="mt-3">
          <Alert tone="error">{error}</Alert>
        </div>
      )}
    </section>
  );
}

function PurchaseSimulator({ card, onDone }: { card: Card; onDone: () => Promise<void> }) {
  const [merchant, setMerchant] = useState("");
  const [amount, setAmount] = useState("");
  const [channel, setChannel] = useState<"in_store" | "online">("in_store");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<CardPurchase | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!merchant.trim() || !isValidAmount(amount)) return;
    setSending(true);
    setError(null);
    setResult(null);
    try {
      setResult(await simulatePurchase(card.id, merchant.trim(), amount, channel === "online"));
      setAmount("");
      await onDone();
    } catch (err) {
      setError(errorText(err, "No se pudo procesar la compra."));
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="mt-6 rounded-2xl border border-dashed border-white/15 p-5">
      <h2 className="text-lg font-semibold text-white">Simular una compra</h2>
      <p className="mt-1 text-sm text-white/60">
        Prueba tu tarjeta como si pagaras en un comercio. Si se aprueba, el monto se descuenta de tu cuenta.
      </p>
      <form
        className="mt-4 grid gap-4 sm:grid-cols-[1fr_9rem_9rem_auto] sm:items-start"
        onSubmit={submit}
      >
        <TextField
          label="Comercio"
          value={merchant}
          maxLength={120}
          placeholder="Librería Central"
          onChange={(e) => setMerchant(e.target.value)}
        />
        <TextField
          label={`Monto (${card.currency})`}
          inputMode="decimal"
          value={amount}
          placeholder="0.00"
          onChange={(e) => setAmount(e.target.value.replace(",", "."))}
        />
        <SelectField
          label="Canal"
          value={channel}
          onChange={(e) => setChannel(e.target.value as "in_store" | "online")}
        >
          <option value="in_store">Presencial</option>
          <option value="online">Por internet</option>
        </SelectField>
        <Button
          type="submit"
          variant="secondary"
          className="sm:mt-7"
          disabled={sending || !merchant.trim() || !isValidAmount(amount)}
        >
          {sending ? "Procesando…" : "Pagar"}
        </Button>
      </form>
      {result && (
        <div className="mt-3">
          {result.approved ? (
            <Alert tone="success">
              Compra aprobada en {result.merchant} por {formatMoney(result.amount, result.currency)}. Código de
              autorización {result.authorization_code}.
            </Alert>
          ) : (
            <Alert tone="error">Compra rechazada: {result.decline_message}</Alert>
          )}
        </div>
      )}
      {error && (
        <div className="mt-3">
          <Alert tone="error">{error}</Alert>
        </div>
      )}
    </section>
  );
}

function PurchaseList({ purchases }: { purchases: CardPurchase[] | null }) {
  return (
    <section className="mt-6">
      <h2 className="text-lg font-semibold text-white">Últimos consumos</h2>
      {purchases === null && <p className="mt-3 text-sm text-white/60">Cargando…</p>}
      {purchases?.length === 0 && <p className="mt-3 text-sm text-white/60">Aún no usas esta tarjeta.</p>}
      {purchases && purchases.length > 0 && (
        <ul className="mt-3 divide-y divide-white/10 rounded-xl border border-white/10">
          {purchases.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 p-3 text-sm">
              <div className="min-w-0">
                <p className="truncate font-medium text-white">{p.merchant}</p>
                <p className="text-xs text-white/50">
                  {formatDateTime(p.created_at)}
                  {p.online && <> · Por internet</>}
                  {!p.approved && p.decline_message && <> · {p.decline_message}</>}
                </p>
              </div>
              <div className="ml-auto text-right">
                <p className={p.approved ? "font-semibold text-white" : "font-semibold text-white/50 line-through"}>
                  -{formatMoney(p.amount, p.currency)}
                </p>
                <p className={p.approved ? "text-xs text-cyan-soft" : "text-xs text-red-300"}>
                  {p.approved ? "Aprobada" : "Rechazada"}
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function IssueCardPanel({
  accounts,
  first,
  onIssued,
}: {
  accounts: { number: string; currency: string }[];
  first: boolean;
  onIssued: (card: Card) => Promise<void>;
}) {
  const [accountNumber, setAccountNumber] = useState(accounts[0].number);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selected = accounts.some((a) => a.number === accountNumber) ? accountNumber : accounts[0].number;

  async function issue() {
    setSending(true);
    setError(null);
    try {
      await onIssued(await issueCard(selected));
    } catch (err) {
      setError(errorText(err, "No se pudo emitir la tarjeta."));
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="mt-8 rounded-2xl border border-white/10 bg-white/[0.03] p-5">
      <h2 className="text-lg font-semibold text-white">
        {first ? "Solicita tu tarjeta virtual" : "Tarjeta para otra cuenta"}
      </h2>
      <p className="mt-1 text-sm text-white/60">
        Se emite al instante y sin costo. Cada cuenta puede tener una tarjeta de débito virtual.
      </p>
      <div className="mt-4 flex flex-col gap-4 sm:flex-row sm:items-end">
        <div className="sm:w-72">
          <SelectField
            label="Cuenta asociada"
            value={selected}
            onChange={(e) => setAccountNumber(e.target.value)}
          >
            {accounts.map((a) => (
              <option key={a.number} value={a.number}>
                Ahorros en {currencyName(a.currency)} {maskAccount(a.number)}
              </option>
            ))}
          </SelectField>
        </div>
        <Button onClick={issue} disabled={sending}>
          {sending ? "Emitiendo…" : "Solicitar tarjeta"}
        </Button>
      </div>
      {error && (
        <div className="mt-3">
          <Alert tone="error">{error}</Alert>
        </div>
      )}
    </section>
  );
}
