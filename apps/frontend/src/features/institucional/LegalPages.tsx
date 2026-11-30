import { Link } from "react-router-dom";
import { AVISO_ACADEMICO } from "./data";
import { PageHeader, Prose } from "./shared";

const ACTUALIZADO = "30 de noviembre de 2026";

export function TerminosPage() {
  return (
    <>
      <PageHeader kicker="Legal" title="Términos y condiciones">
        Última actualización: {ACTUALIZADO}.
      </PageHeader>
      <Prose>
        <p>
          <strong>Aviso:</strong> {AVISO_ACADEMICO}
        </p>

        <h2>1. Quiénes pueden usar Luma Bank</h2>
        <p>
          Personas naturales mayores de 18 años, con DNI vigente, que completen la verificación de identidad y la
          prueba de vida. Cada persona puede tener hasta tres cuentas por moneda.
        </p>

        <h2>2. Tu cuenta y tus credenciales</h2>
        <ul>
          <li>Ingresas con tu rostro o, como alternativa, con tu contraseña y un código TOTP.</li>
          <li>Eres responsable de no compartir tu contraseña ni el dispositivo donde generas tus códigos.</li>
          <li>
            Tras varios intentos fallidos bloqueamos el acceso temporalmente y te avisamos por correo. La sesión se
            cierra tras 5 minutos sin actividad.
          </li>
        </ul>

        <h2>3. Operaciones</h2>
        <ul>
          <li>Las transferencias entre cuentas de Luma Bank se aplican al instante y no se pueden anular.</li>
          <li>
            Las conversiones usan el tipo de cambio publicado por SUNAT. Las tasas, comisiones y límites vigentes
            están en el <Link to="/tasas">tarifario</Link>.
          </li>
          <li>Te enviamos un correo por cada operación completada.</li>
        </ul>

        <h2>4. Tarjeta de débito virtual</h2>
        <p>
          Puedes congelarla, fijar su límite diario y activar o desactivar las compras por internet. Mientras esté
          congelada rechazaremos cualquier consumo. El banco puede bloquearla si detecta un uso indebido, con la
          aprobación de dos personas de su equipo.
        </p>

        <h2>5. Intereses</h2>
        <p>
          Tu cuenta de ahorro gana la TREA vigente publicada. Los intereses se calculan cada día y se abonan al cierre
          de cada mes.
        </p>

        <h2>6. Reclamos</h2>
        <p>
          Puedes presentar un reclamo o una queja en nuestro{" "}
          <Link to="/libro-de-reclamaciones">Libro de Reclamaciones virtual</Link>. Te responderemos por correo en un
          plazo máximo de 15 días hábiles.
        </p>

        <h2>7. Cambios</h2>
        <p>Si cambiamos estos términos, publicaremos la nueva versión en esta página con su fecha de actualización.</p>
      </Prose>
    </>
  );
}

export function PrivacidadPage() {
  return (
    <>
      <PageHeader kicker="Legal" title="Política de privacidad">
        Cómo tratamos tus datos personales, según la Ley N.° 29733, Ley de Protección de Datos Personales, y su
        reglamento. Última actualización: {ACTUALIZADO}.
      </PageHeader>
      <Prose>
        <p>
          <strong>Aviso:</strong> {AVISO_ACADEMICO}
        </p>

        <h2>Qué datos tratamos</h2>
        <ul>
          <li>Identificación: DNI, nombres y apellidos (validados con RENIEC), fecha de nacimiento.</li>
          <li>Contacto: correo electrónico y, si nos lo das en un reclamo, teléfono y domicilio.</li>
          <li>
            Biométricos: una huella numérica de tu rostro, cifrada. <strong>No guardamos fotos ni videos.</strong>
          </li>
          <li>Financieros: tus cuentas, saldos, operaciones y la configuración de tu tarjeta.</li>
          <li>Seguridad: intentos de ingreso, dirección IP y navegador, para detectar fraudes.</li>
        </ul>

        <h2>Para qué los usamos</h2>
        <ul>
          <li>Verificar tu identidad al abrir la cuenta y en cada ingreso.</li>
          <li>Ejecutar tus operaciones y enviarte sus constancias por correo.</li>
          <li>Prevenir fraudes y suplantaciones, y atender tus reclamos.</li>
        </ul>
        <p>No vendemos tus datos ni los usamos con fines publicitarios.</p>

        <h2>Cómo los protegemos</h2>
        <p>
          La huella facial y el secreto de tu segundo factor se guardan cifrados. El acceso del personal es por roles,
          las acciones sensibles requieren la aprobación de una segunda persona y todo queda en una bitácora que no se
          puede alterar.
        </p>

        <h2>Con quién los compartimos</h2>
        <p>
          Solo con los proveedores necesarios para operar: el servicio de validación de identidad ante RENIEC y la
          infraestructura en la nube donde se alojan la aplicación y la base de datos.
        </p>

        <h2>Tus derechos</h2>
        <p>
          Puedes solicitar el acceso, la rectificación, la cancelación o la oposición al tratamiento de tus datos
          (derechos ARCO). Escríbenos a través del{" "}
          <Link to="/libro-de-reclamaciones">Libro de Reclamaciones virtual</Link> indicando tu pedido.
        </p>

        <h2>Cuánto tiempo los conservamos</h2>
        <p>
          Mientras tengas una cuenta con nosotros y, después, el tiempo que exijan las obligaciones de registro y
          auditoría. La bitácora de seguridad no se borra.
        </p>
      </Prose>
    </>
  );
}
