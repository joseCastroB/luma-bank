import { expect, test } from "@playwright/test";

test.describe("HU01 Landing y navegación pública", () => {
  test("CP-F01 la landing presenta la propuesta de valor", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Tu dinero");
    await expect(page.getByRole("link", { name: "Abrir cuenta" }).first()).toBeVisible();
    await expect(page.getByRole("link", { name: "Banca por Internet" }).first()).toBeVisible();
  });

  test("CP-F02 'Abrir cuenta' lleva al registro", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("link", { name: "Abrir cuenta" }).first().click();
    await expect(page).toHaveURL(/\/registro$/);
    await expect(page.getByRole("heading", { name: "Abrir cuenta" })).toBeVisible();
  });

  test("CP-F03 'Banca por Internet' lleva al login", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("link", { name: "Banca por Internet" }).first().click();
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole("heading", { name: "Banca por Internet" })).toBeVisible();
  });

  test("CP-F04 una ruta inexistente muestra la página 404", async ({ page }) => {
    await page.goto("/no-existe");
    await expect(page.getByText("Esta página no existe")).toBeVisible();
    await page.getByRole("link", { name: "Ir al inicio" }).click();
    await expect(page).toHaveURL(/\/$/);
  });

  for (const ruta of ["/app", "/app/transferir", "/app/convertir", "/app/seguridad"]) {
    test(`CP-F05 sin sesión, ${ruta} redirige al login`, async ({ page }) => {
      await page.goto(ruta);
      await expect(page).toHaveURL(/\/login$/);
    });
  }
});

test.describe("HU19 (Gantt) Sitio público institucional", () => {
  test("CP-F43 la TREA vigente se ve sin sesión y lleva al tarifario", async ({ page }) => {
    await page.goto("/");
    const trea = page.getByText(/^TREA en soles$/);
    await expect(trea).toBeVisible();
    await page.getByRole("link", { name: "Ver tasas y tarifario →" }).click();
    await expect(page).toHaveURL(/\/tasas$/);
    await expect(page.getByRole("heading", { name: "Lo que ganas y lo que pagas" })).toBeVisible();
    await expect(page.getByText(/^Ahorros en soles$/)).toBeVisible();
    await expect(page.getByText(/% TREA/).first()).toBeVisible();
    await expect(page.getByRole("table", { name: "Comisiones y límites de Luma Bank" })).toBeVisible();
  });

  for (const [enlace, titulo] of [
    ["Nosotros", "Un banco que cabe en tu navegador"],
    ["Preguntas frecuentes", "Preguntas frecuentes"],
    ["Términos y condiciones", "Términos y condiciones"],
    ["Política de privacidad", "Política de privacidad"],
    ["Libro de Reclamaciones", "Libro de Reclamaciones"],
  ]) {
    test(`CP-F44 el pie de página lleva a ${enlace}`, async ({ page }) => {
      await page.goto("/");
      await page.getByRole("contentinfo").getByRole("link", { name: enlace, exact: true }).click();
      await expect(page.getByRole("heading", { level: 1, name: titulo })).toBeVisible();
      // Llega arriba de la página, no a la altura del pie desde donde se hizo clic
      // (el desplazamiento es suave: se espera a que termine).
      await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0);
    });
  }

  test("CP-F45 el Libro de Reclamaciones registra el reclamo y entrega un código", async ({ page }) => {
    await page.goto("/libro-de-reclamaciones");
    await page.getByLabel("Nombre completo").fill("Rosa María Quispe");
    await page.getByLabel("Número de documento").fill("45678912");
    await page.getByLabel("Correo electrónico").fill("rosa.e2e@lumabank.test");
    await page.getByLabel("Domicilio").fill("Av. Arequipa 123, Lima");
    await page.getByLabel("¿Sobre qué es?").selectOption("transfer");
    await page.getByLabel("Monto reclamado (S/, opcional)").fill("150");
    await page.getByLabel("Queja").check();
    await page.getByLabel("¿Qué pasó?").fill("La atención por el chat de soporte demoró más de una hora en responder.");
    await page.getByLabel("¿Qué nos pides?").fill("Que mejoren los tiempos de respuesta del chat.");

    // Sin aceptar la privacidad, el reclamo no se registra.
    await page.getByRole("button", { name: "Enviar al Libro de Reclamaciones" }).click();
    await expect(page.getByText("Debes aceptar la política de privacidad")).toBeVisible();

    await page.getByLabel(/Acepto que Luma Bank trate mis datos/).check();
    await page.getByRole("button", { name: "Enviar al Libro de Reclamaciones" }).click();
    const constancia = page.getByRole("status");
    await expect(constancia).toContainText(/Registramos tu queja con el código LR-\d{4}-\d{6}/);
    await expect(constancia).toContainText("rosa.e2e@lumabank.test");
    await expect(constancia).toContainText("Respuesta a más tardar");
  });
});
