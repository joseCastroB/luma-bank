import { useState } from "react";
import { Link } from "react-router-dom";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Container } from "@/components/ui/Container";
import { SelectField } from "@/components/ui/SelectField";
import { TextField } from "@/components/ui/TextField";
import { ApiError, submitComplaint, type ComplaintPayload, type ComplaintReceipt } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/money";
import { AVISO_ACADEMICO } from "./data";
import { PageHeader } from "./shared";

const VACIO: ComplaintPayload = {
  type: "claim",
  full_name: "",
  document_type: "dni",
  document_number: "",
  email: "",
  phone: "",
  address: "",
  product: "savings",
  amount: "",
  detail: "",
  request: "",
  accepts_privacy: false,
};

type Errores = Partial<Record<keyof ComplaintPayload, string>>;

function erroresDe(err: unknown): Errores {
  if (!(err instanceof ApiError) || !err.payload || typeof err.payload !== "object") return {};
  const salida: Errores = {};
  for (const [campo, mensajes] of Object.entries(err.payload as Record<string, unknown>)) {
    if (Array.isArray(mensajes) && typeof mensajes[0] === "string") {
      salida[campo as keyof ComplaintPayload] = mensajes[0];
    }
  }
  return salida;
}

/** Libro de Reclamaciones virtual: abierto a cualquier persona, sea o no cliente. */
export function ReclamacionesPage() {
  const [form, setForm] = useState<ComplaintPayload>(VACIO);
  const [errores, setErrores] = useState<Errores>({});
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [constancia, setConstancia] = useState<ComplaintReceipt | null>(null);

  const cambiar = <K extends keyof ComplaintPayload>(campo: K, valor: ComplaintPayload[K]) => {
    setForm((f) => ({ ...f, [campo]: valor }));
    setErrores((e) => ({ ...e, [campo]: undefined }));
  };

  async function enviar(e: React.FormEvent) {
    e.preventDefault();
    setEnviando(true);
    setError(null);
    try {
      const payload = { ...form, amount: form.amount?.trim() ? form.amount.trim() : undefined };
      setConstancia(await submitComplaint(payload));
      setForm(VACIO);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      const porCampo = erroresDe(err);
      setErrores(porCampo);
      setError(
        Object.keys(porCampo).length > 0
          ? "Revisa los campos marcados."
          : err instanceof ApiError
            ? err.message
            : "No pudimos registrar tu reclamo. Inténtalo en unos minutos.",
      );
    } finally {
      setEnviando(false);
    }
  }

  return (
    <>
      <PageHeader kicker="Atención al cliente" title="Libro de Reclamaciones">
        Conforme al Código de Protección y Defensa del Consumidor (Ley N.° 29571). Te responderemos por correo en
        un plazo máximo de 15 días hábiles.
      </PageHeader>

      <section className="bg-ink text-white">
        <Container className="grid gap-10 py-12 sm:py-16 lg:grid-cols-[2fr_1fr]">
          <div>
            {constancia ? (
              <div className="flex flex-col gap-4" role="status">
                <Alert tone="success">
                  Registramos tu {constancia.type_label} con el código <strong>{constancia.code}</strong>.
                </Alert>
                <dl className="divide-y divide-white/10 rounded-xl border border-white/10 text-sm">
                  <Dato etiqueta="Código" valor={constancia.code} />
                  <Dato etiqueta="Fecha de registro" valor={formatDateTime(constancia.created_at)} />
                  <Dato etiqueta="Respuesta a más tardar" valor={formatDate(constancia.due_date)} />
                  <Dato etiqueta="Enviamos la constancia a" valor={constancia.email} />
                </dl>
                <div>
                  <Button variant="ghost" onClick={() => setConstancia(null)}>
                    Registrar otro
                  </Button>
                </div>
              </div>
            ) : (
              <form className="flex flex-col gap-8" onSubmit={enviar} noValidate>
                <fieldset className="flex flex-col gap-4">
                  <legend className="mb-2 text-lg font-semibold">1. Tus datos</legend>
                  <TextField
                    label="Nombre completo"
                    autoComplete="name"
                    value={form.full_name}
                    onChange={(e) => cambiar("full_name", e.target.value)}
                    error={errores.full_name}
                    required
                  />
                  <div className="grid gap-4 sm:grid-cols-[12rem_1fr]">
                    <SelectField
                      label="Documento"
                      value={form.document_type}
                      onChange={(e) => cambiar("document_type", e.target.value as ComplaintPayload["document_type"])}
                    >
                      <option value="dni">DNI</option>
                      <option value="ce">Carné de extranjería</option>
                    </SelectField>
                    <TextField
                      label="Número de documento"
                      inputMode={form.document_type === "dni" ? "numeric" : "text"}
                      maxLength={12}
                      value={form.document_number}
                      onChange={(e) => cambiar("document_number", e.target.value.trim())}
                      error={errores.document_number}
                      required
                    />
                  </div>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <TextField
                      label="Correo electrónico"
                      type="email"
                      autoComplete="email"
                      value={form.email}
                      onChange={(e) => cambiar("email", e.target.value)}
                      error={errores.email}
                      hint="Aquí te enviamos la constancia y la respuesta."
                      required
                    />
                    <TextField
                      label="Teléfono (opcional)"
                      type="tel"
                      autoComplete="tel"
                      value={form.phone}
                      onChange={(e) => cambiar("phone", e.target.value)}
                      error={errores.phone}
                    />
                  </div>
                  <TextField
                    label="Domicilio"
                    autoComplete="street-address"
                    value={form.address}
                    onChange={(e) => cambiar("address", e.target.value)}
                    error={errores.address}
                    required
                  />
                </fieldset>

                <fieldset className="flex flex-col gap-4">
                  <legend className="mb-2 text-lg font-semibold">2. Producto o servicio</legend>
                  <div className="grid gap-4 sm:grid-cols-[1fr_12rem]">
                    <SelectField
                      label="¿Sobre qué es?"
                      value={form.product}
                      onChange={(e) => cambiar("product", e.target.value as ComplaintPayload["product"])}
                    >
                      <option value="savings">Cuenta de ahorro</option>
                      <option value="card">Tarjeta de débito virtual</option>
                      <option value="transfer">Transferencias y conversiones</option>
                      <option value="online">Banca por internet</option>
                      <option value="other">Otro</option>
                    </SelectField>
                    <TextField
                      label="Monto reclamado (S/, opcional)"
                      inputMode="decimal"
                      value={form.amount}
                      onChange={(e) => cambiar("amount", e.target.value.replace(",", "."))}
                      error={errores.amount}
                    />
                  </div>
                </fieldset>

                <fieldset className="flex flex-col gap-4">
                  <legend className="mb-2 text-lg font-semibold">3. Detalle</legend>
                  <div className="flex flex-wrap gap-6" role="radiogroup" aria-label="Tipo">
                    <Opcion
                      nombre="type"
                      valor="claim"
                      actual={form.type}
                      onChange={() => cambiar("type", "claim")}
                      titulo="Reclamo"
                      ayuda="Disconformidad con un producto o servicio."
                    />
                    <Opcion
                      nombre="type"
                      valor="complaint"
                      actual={form.type}
                      onChange={() => cambiar("type", "complaint")}
                      titulo="Queja"
                      ayuda="Malestar por la atención recibida."
                    />
                  </div>
                  <AreaTexto
                    etiqueta="¿Qué pasó?"
                    valor={form.detail}
                    maximo={2000}
                    onChange={(v) => cambiar("detail", v)}
                    error={errores.detail}
                  />
                  <AreaTexto
                    etiqueta="¿Qué nos pides?"
                    valor={form.request}
                    maximo={1000}
                    onChange={(v) => cambiar("request", v)}
                    error={errores.request}
                  />
                </fieldset>

                <div className="flex flex-col gap-1.5">
                  <label className="flex items-start gap-3 text-sm text-white/80">
                    <input
                      type="checkbox"
                      className="mt-1 h-4 w-4 accent-cyan"
                      checked={form.accepts_privacy}
                      onChange={(e) => cambiar("accepts_privacy", e.target.checked)}
                    />
                    <span>
                      Acepto que Luma Bank trate mis datos para atender este reclamo, según su{" "}
                      <Link to="/privacidad" className="text-cyan underline">
                        política de privacidad
                      </Link>
                      .
                    </span>
                  </label>
                  {errores.accepts_privacy && (
                    <p className="text-xs font-medium text-red-400">{errores.accepts_privacy}</p>
                  )}
                </div>

                {error && <Alert tone="error">{error}</Alert>}
                <div>
                  <Button type="submit" disabled={enviando}>
                    {enviando ? "Enviando…" : "Enviar al Libro de Reclamaciones"}
                  </Button>
                </div>
              </form>
            )}
          </div>

          <aside className="flex flex-col gap-4 text-sm text-white/65">
            <div className="rounded-2xl border border-white/10 bg-white/[0.03] p-5">
              <h2 className="font-semibold text-white">Antes de enviar</h2>
              <ul className="mt-3 list-disc space-y-2 pl-5">
                <li>No escribas contraseñas, códigos de verificación ni números de tarjeta.</li>
                <li>Si es sobre una operación, incluye su código (empieza con LB).</li>
                <li>Recibirás una constancia con tu código en el correo que indiques.</li>
              </ul>
            </div>
            <p className="rounded-2xl border border-white/15 bg-white/5 p-5">{AVISO_ACADEMICO}</p>
          </aside>
        </Container>
      </section>
    </>
  );
}

function Dato({ etiqueta, valor }: { etiqueta: string; valor: string }) {
  return (
    <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 p-3">
      <dt className="text-white/60">{etiqueta}</dt>
      <dd className="font-medium break-all text-white">{valor}</dd>
    </div>
  );
}

function Opcion(props: {
  nombre: string;
  valor: string;
  actual: string;
  onChange: () => void;
  titulo: string;
  ayuda: string;
}) {
  return (
    <label className="flex max-w-xs items-start gap-3">
      <input
        type="radio"
        name={props.nombre}
        value={props.valor}
        checked={props.actual === props.valor}
        onChange={props.onChange}
        className="mt-1 h-4 w-4 accent-cyan"
      />
      <span>
        <span className="font-medium text-white">{props.titulo}</span>
        <span className="block text-xs text-white/60">{props.ayuda}</span>
      </span>
    </label>
  );
}

function AreaTexto(props: {
  etiqueta: string;
  valor: string;
  maximo: number;
  onChange: (valor: string) => void;
  error?: string;
}) {
  const id = `area-${props.etiqueta.replace(/\W+/g, "-")}`;
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium text-white/90">
        {props.etiqueta}
      </label>
      <textarea
        id={id}
        rows={4}
        maxLength={props.maximo}
        value={props.valor}
        onChange={(e) => props.onChange(e.target.value)}
        aria-invalid={props.error ? true : undefined}
        className={
          "rounded-lg border bg-charcoal px-3 py-2.5 text-sm text-white outline-none transition focus:border-cyan " +
          (props.error ? "border-red-500/70" : "border-white/15")
        }
        required
      />
      <div className="flex justify-between text-xs">
        <span className="font-medium text-red-400">{props.error}</span>
        <span className="text-white/50">
          {props.valor.length}/{props.maximo}
        </span>
      </div>
    </div>
  );
}
