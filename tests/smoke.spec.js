const { test, expect } = require('@playwright/test');

test.describe.configure({ mode: 'serial' });
let page;
const errors = [];

test.beforeAll(async ({ browser }) => {
  page = await browser.newPage();
  // Opening a page address directly makes Streamlit probe under that path, get a 404 and fall back.
  const probe = /\/_stcore\/(health|host-config)$/;
  page.on('console', m => m.type() === 'error' && !probe.test(m.location().url) && errors.push(m.text()));
  page.on('pageerror', e => errors.push(e.message));
  await page.goto('/');
});

const main = () => page.getByTestId('stMain');
const nav = name => page.getByRole('link', { name, exact: true }).click();
const heading = name => expect(page.getByRole('heading', { name })).toBeVisible();
const count = () => main().getByText(/^\d+ of \d{3} judges$/);
const noAppError = () => expect(page.getByTestId('stException')).toHaveCount(0);

test('overview shows headline numbers and leading candidates (SPEC 1)', async () => {
  await heading(/Collegium Tracker/);
  await expect(main().getByTestId('stMetric')).toHaveCount(4);
  await expect(main().locator('.js-plotly-plot')).toBeVisible();
  await noAppError();
});

test('rankings search and filters narrow the list and survive a page change', async () => {
  await nav('Rankings');
  await expect(main().getByText(/^(\d{3}) of \1 judges$/)).toBeVisible();
  const box = main().getByLabel('Search by name');
  await box.fill('Ghuge');
  await box.press('Enter');
  await expect(count()).toHaveText(/^1 of/);
  await nav('Method');
  await heading('How well it has worked');
  await nav('Rankings');
  await expect(box).toHaveValue('Ghuge');
  await expect(count()).toHaveText(/^1 of/);
  await box.fill('');
  await box.press('Enter');
  await main().getByText('Filters').click();
  await main().getByText('Women only').click();
  await expect(count()).toHaveText(/^1\d\d of/);
  await main().getByText('Women only').click();
});

test('a judge can be linked to directly (SPEC 7, 8, 9)', async () => {
  await page.goto('/judge?judge=Lisa%20Gill');
  await heading('Lisa Gill');
  await expect(main().getByTestId('stMetric')).toHaveCount(3);
  await expect(main().getByText(/Not recorded/)).toBeVisible();
  await expect(main().locator('.js-plotly-plot')).toBeVisible();
  await noAppError();
});

test('looking a judge up on the overview opens their profile', async () => {
  await nav('Overview');
  const box = main().getByRole('combobox', { name: /Look one up/ });
  await box.click();
  await box.fill('Vibhu Bakhru');
  await page.getByRole('option', { name: 'Vibhu Bakhru' }).click();
  await main().getByRole('button', { name: 'Open profile' }).click();
  await heading('Vibhu Bakhru');
  await expect(page).toHaveURL(/judge\?judge=Vibhu/);
});

test('compare, High Courts, collegium and method render (SPEC 3, 4, 6)', async () => {
  await nav('Compare');
  await expect(main().getByTestId('stMetric')).toHaveCount(6);
  await nav('High Courts');
  await heading('High Courts on the Supreme Court');
  await expect(main().getByTestId('stDataFrame')).toBeVisible();
  await nav('Collegium');
  await expect(main().getByTestId('stDataFrame')).toHaveCount(2);
  await nav('Method');
  await expect(main().getByText('Read the numbers with these limits')).toBeVisible();
  await noAppError();
});

test('switching model keeps the page working', async () => {
  await page.getByTestId('stExpandSidebarButton').or(page.getByTestId('stSidebar')).first().click();
  await page.getByTestId('stSidebar').getByText('Decision trees').click();
  await nav('Judge');
  await expect(main().locator('.js-plotly-plot')).toBeVisible();
  await noAppError();
});

test('fits a phone screen', async () => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await heading(/Collegium Tracker/);
  await expect(main().locator('.js-plotly-plot')).toBeVisible();
  const overflow = await page.evaluate(() => {
    const el = document.querySelector('[data-testid="stMain"]');
    return el.scrollWidth - el.clientWidth;
  });
  expect(overflow).toBeLessThanOrEqual(1);
});

test('no console errors', async () => {
  expect(errors).toEqual([]);
});
