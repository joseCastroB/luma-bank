import { Alert } from "@/components/ui/Alert";
import { Container } from "@/components/ui/Container";
import { currencyName, formatDate, formatMoney } from "@/lib/money";
import { usePublicRates } from "./data";
import { PageHeader } from "./shared";

/** Tasas y tarifario público: TREA vigente, tipo de cambio y comisiones (sin sesión). */
export function TasasPage() {
  const { rates, error } = usePublicRates();

  return (
    <>
      <PageHeader kicker="Tasas y tarifario" title="Lo que ganas y lo que pagas">
        Las tasas se leen en vivo del sistema: son las mismas con las que se calculan tus intereses.
      </PageHeader>

      <section className="bg-ink text-white">
        <Container className="flex flex-col gap-12 py-12 sm:py-16">
          {error && <Alert tone="error">No pudimos cargar las tasas. Inténtalo en unos minutos.</Alert>}
          {!error && !rates && <p className="text-white/60">Cargando tasas…</p>}

          {rates && (
            <>
              <div>
                <h2 className="text-2xl font-bold">Cuenta de ahorro remunerada</h2>
                <p className="mt-2 max-w-2xl text-sm text-white/60">
                  TREA: tasa de rendimiento efectivo anual. Los intereses se calculan cada día y se abonan a
                  tu cuenta al cierre de cada mes.
                </p>
                {rates.savings_rates.length === 0 ? (
                  <p className="mt-6 text-sm text-white/60">Aún no hay una TREA publicada.</p>
                ) : (
                  <div className="mt-6 grid gap-4 sm:grid-cols-2">
                    {rates.savings_rates.map((r) => (
                      <div key={r.currency} className="rounded-2xl border border-cyan/30 bg-white/[0.03] p-6">
                        <p className="text-xs font-semibold uppercase tracking-wide text-cyan">
                          Ahorros en {currencyName(r.currency)}
                        </p>
                        <p className="mt-2 text-5xl font-extrabold">
                          {r.trea}% <span className="text-base font-semibold text-white/60">TREA</span>
                        </p>
                        <p className="mt-2 text-xs text-white/50">Vigente desde el {formatDate(r.valid_from)}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <h2 className="text-2xl font-bold">Tipo de cambio</h2>
                {rates.exchange_rate ? (
                  <>
                    <dl className="mt-6 grid max-w-xl grid-cols-2 gap-4">
                      <div className="rounded-2xl border border-white/10 bg-white/[0.03] p-5">
                        <dt className="text-xs text-white/50">Compra (vendes dólares)</dt>
                        <dd className="mt-1 text-3xl font-bold">S/ {rates.exchange_rate.buy}</dd>
                      </div>
                      <div className="rounded-2xl border border-white/10 bg-white/[0.03] p-5">
                        <dt className="text-xs text-white/50">Venta (compras dólares)</dt>
                        <dd className="mt-1 text-3xl font-bold">S/ {rates.exchange_rate.sell}</dd>
                      </div>
                    </dl>
                    <p className="mt-3 text-xs text-white/50">
                      Publicado por {rates.exchange_rate.source} el {formatDate(rates.exchange_rate.date)}. Es el que
                      aplicamos en tus conversiones, sin recargos.
                    </p>
                  </>
                ) : (
                  <p className="mt-4 text-sm text-white/60">
                    El tipo de cambio oficial no está disponible en este momento.
                  </p>
                )}
              </div>

              <div>
                <h2 className="text-2xl font-bold">Tarifario</h2>
                <div className="mt-6 overflow-x-auto rounded-2xl border border-white/10">
                  <table className="w-full min-w-[32rem] text-left text-sm">
                    <caption className="sr-only">Comisiones y límites de Luma Bank</caption>
                    <thead className="bg-white/5 text-xs uppercase tracking-wide text-white/60">
                      <tr>
                        <th scope="col" className="px-4 py-3">
                          Concepto
                        </th>
                        <th scope="col" className="px-4 py-3">
                          Costo o límite
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/10">
                      <Fila concepto="Apertura y mantenimiento de cuenta" valor="Gratis" />
                      <Fila concepto="Transferencias entre tus cuentas y a clientes Luma Bank" valor="Gratis" />
                      <Fila
                        concepto="Transferencias a otros bancos (CCI)"
                        valor={
                          Number(rates.fees.interbank_transfer) > 0
                            ? formatMoney(rates.fees.interbank_transfer, "PEN")
                            : "Gratis"
                        }
                      />
                      <Fila concepto="Conversión de moneda" valor="Sin comisión: tipo de cambio de SUNAT" />
                      <Fila concepto="Emisión de tarjeta de débito virtual" valor="Gratis" />
                      <Fila
                        concepto="Monto máximo por operación"
                        valor={formatMoney(rates.fees.transfer_max_amount, "PEN")}
                      />
                      <Fila
                        concepto="Código de verificación en transferencias a terceros desde"
                        valor={porMoneda(rates.fees.totp_threshold)}
                      />
                      <Fila
                        concepto="Límite diario de la tarjeta (al emitirla / máximo)"
                        valor={Object.keys(rates.fees.card_default_daily_limit)
                          .map(
                            (c) =>
                              `${formatMoney(rates.fees.card_default_daily_limit[c], c)} / ${formatMoney(rates.fees.card_max_daily_limit[c], c)}`,
                          )
                          .join(" · ")}
                      />
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </Container>
      </section>
    </>
  );
}

function Fila({ concepto, valor }: { concepto: string; valor: string }) {
  return (
    <tr>
      <th scope="row" className="px-4 py-3 font-normal text-white/75">
        {concepto}
      </th>
      <td className="px-4 py-3 font-semibold text-white">{valor}</td>
    </tr>
  );
}

function porMoneda(montos: Record<string, string>): string {
  return Object.entries(montos)
    .map(([moneda, monto]) => formatMoney(monto, moneda))
    .join(" · ");
}
