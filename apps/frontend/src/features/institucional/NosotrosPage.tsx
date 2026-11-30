import { ButtonLink } from "@/components/ui/Button";
import { Container } from "@/components/ui/Container";
import { PageHeader } from "./shared";

const medidas = [
  {
    titulo: "Tu rostro no se guarda como foto",
    cuerpo:
      "Al registrarte convertimos tu rostro en una huella numérica (un vector de 128 valores) y la guardamos cifrada con AES-256-GCM. Nadie puede reconstruir tu cara a partir de ella.",
  },
  {
    titulo: "Prueba de vida en cada ingreso",
    cuerpo:
      "Te pedimos parpadear y girar la cabeza para confirmar que eres una persona real y no una foto o un video. Un intento que falla se registra y genera una alerta de posible suplantación.",
  },
  {
    titulo: "Segundo factor cuando hace falta",
    cuerpo:
      "Si el rostro no coincide, puedes ingresar con tu contraseña y un código TOTP de tu app de autenticación. También lo pedimos en transferencias a terceros por montos altos.",
  },
  {
    titulo: "Bloqueos y alertas automáticas",
    cuerpo:
      "Tras varios intentos fallidos bloqueamos el acceso y te avisamos por correo. Nuestro equipo de seguridad monitorea los intentos sospechosos en tiempo real.",
  },
  {
    titulo: "Cuatro ojos en el banco",
    cuerpo:
      "Ninguna persona del equipo puede desbloquear tu acceso, congelar tu cuenta o bloquear tu tarjeta por sí sola: otra persona debe aprobarlo.",
  },
  {
    titulo: "Bitácora inalterable",
    cuerpo:
      "Cada acción sensible queda registrada en una bitácora encadenada con hashes. Si alguien intentara modificarla, lo detectaríamos.",
  },
];

/** Quiénes somos y cómo protegemos los datos (sitio institucional). */
export function NosotrosPage() {
  return (
    <>
      <PageHeader kicker="Nosotros" title="Un banco que cabe en tu navegador">
        Luma Bank nació para que abrir una cuenta y manejar tu dinero no requiera agencias, colas ni papeles.
      </PageHeader>

      <section className="bg-ink text-white">
        <Container className="grid gap-12 py-12 sm:py-16 lg:grid-cols-[1fr_2fr]">
          <div>
            <h2 className="text-2xl font-bold">Lo que hacemos</h2>
            <p className="mt-3 text-sm leading-relaxed text-white/65">
              Una cuenta de ahorro remunerada en soles y dólares, transferencias inmediatas, conversión al tipo de
              cambio oficial, una tarjeta de débito virtual que controlas tú y estados de cuenta en PDF. Todo en la
              web, con tu DNI y tu rostro.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <ButtonLink to="/registro" variant="primary">
                Abrir cuenta
              </ButtonLink>
              <ButtonLink to="/tasas" variant="secondary">
                Ver tasas
              </ButtonLink>
            </div>
          </div>

          <div>
            <h2 className="text-2xl font-bold" id="seguridad">
              Cómo protegemos tu dinero y tus datos
            </h2>
            <ul className="mt-6 grid gap-4 sm:grid-cols-2">
              {medidas.map((m) => (
                <li key={m.titulo} className="rounded-2xl border border-white/10 bg-white/[0.03] p-5">
                  <h3 className="font-semibold text-white">{m.titulo}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-white/60">{m.cuerpo}</p>
                </li>
              ))}
            </ul>
          </div>
        </Container>
      </section>

    </>
  );
}
