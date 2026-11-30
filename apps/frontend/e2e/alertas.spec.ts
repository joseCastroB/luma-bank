import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { API_URL, CLIENTE_ALERTA, OFICIAL_SEGURIDAD, PANEL_URL } from "./datos";
import { acciones, entrar } from "./panel";

const SUPLANTACION = "posible suplantación: falló la prueba de vida";

// Un solo caso: el intento crea la alerta que después se ve, se exporta y se atiende.
test("CP-F42 un intento de suplantación genera una alerta que se exporta y se atiende", async ({
  page,
  request,
}) => {
  test.setTimeout(90_000);

  await test.step("alguien intenta entrar sin pasar la prueba de vida", async () => {
    const resp = await request.post(`${API_URL}/api/v1/accounts/login/facial/`, {
      data: {
        identifier: CLIENTE_ALERTA,
        face_descriptor: Array.from({ length: 128 }, () => 0.01),
        liveness: { passed: false, checks: [] },
      },
    });
    expect(resp.status()).toBe(400);
  });

  const fila = page.locator("#result_list tbody tr", { hasText: CLIENTE_ALERTA });

  await test.step("el oficial de seguridad la ve en el monitoreo", async () => {
    await entrar(page, OFICIAL_SEGURIDAD);
    await page.goto(`${PANEL_URL}backoffice/securityalert/?status__exact=open`);
    await expect(page.getByRole("heading", { name: "Monitoreo de alertas de seguridad" })).toBeVisible();
    await expect(page.getByLabel("Resumen de alertas")).toContainText("posibles suplantaciones sin atender");
    await expect(fila).toContainText(SUPLANTACION);
    await expect(fila).toContainText("ALTA");
    expect(await acciones(page)).toEqual(expect.arrayContaining(["marcar_atendidas", "exportar_csv"]));
  });

  await test.step("exporta el reporte", async () => {
    await fila.locator('input[name="_selected_action"]').check();
    await page.locator('select[name="action"]').selectOption("exportar_csv");
    const descarga = page.waitForEvent("download");
    await page.locator('button[name="index"]').click();
    const archivo = await descarga;
    expect(archivo.suggestedFilename()).toMatch(/^alertas-seguridad-\d{8}-\d{4}\.csv$/);
    const contenido = readFileSync(await archivo.path(), "utf-8");
    expect(contenido).toContain(SUPLANTACION);
    expect(contenido).toContain(CLIENTE_ALERTA);
  });

  await test.step("la marca como atendida", async () => {
    await page.goto(`${PANEL_URL}backoffice/securityalert/?status__exact=open`);
    await fila.locator('input[name="_selected_action"]').check();
    await page.locator('select[name="action"]').selectOption("marcar_atendidas");
    await page.locator('button[name="index"]').click();
    await expect(page.locator(".messagelist")).toContainText("Alertas atendidas: 1.");
    await expect(fila).toHaveCount(0);
  });
});
