const { test, expect } = require('@playwright/test');

test.describe.configure({ mode: 'serial' });
let page;
const errors = [];

test.beforeAll(async ({ browser }) => {
  page = await browser.newPage();
  page.on('console', m => m.type() === 'error' && errors.push(m.text()));
  page.on('pageerror', e => errors.push(e.message));
  await page.goto('/');
});

const panel = () => page.getByRole('tabpanel').filter({ visible: true });
const openTab = name => page.getByRole('tab', { name }).click();
const noAppError = () => expect(page.getByTestId('stException')).toHaveCount(0);

test('loads the rankings (SPEC 1)', async () => {
  await expect(page.getByRole('heading', { name: /Collegium Tracker/ })).toBeVisible();
  await expect(panel().getByText(/^\d{3} of \d{3} judges$/)).toBeVisible();
  await noAppError();
});

test('search narrows the list', async () => {
  const box = panel().getByLabel('Search by name');
  await box.fill('Ghuge');
  await box.press('Enter');
  await expect(panel().getByText(/^1 of \d{3} judges$/)).toBeVisible();
  await box.fill('');
  await box.press('Enter');
  await expect(panel().getByText(/^(\d{3}) of \1 judges$/)).toBeVisible();
});

test('women filter narrows the list', async () => {
  await panel().getByText('Women only').click();
  await expect(panel().getByText(/^1\d\d of \d{3} judges$/)).toBeVisible();
  await panel().getByText('Women only').click();
});

test('judge page shows chances, facts and factors (SPEC 7, 8, 9)', async () => {
  await openTab('Judge');
  await expect(panel().getByTestId('stMetric')).toHaveCount(3);
  await expect(panel().getByText(/Not recorded/)).toBeVisible();
  await expect(panel().locator('.js-plotly-plot')).toBeVisible();
  if (require('fs').existsSync('data/judgments_current.csv')) {
    await expect(panel().getByText(/Judgments and orders/).first()).toBeVisible();
  }
  await panel().getByText('Before retirement', { exact: true }).last().click();
  await expect(panel().locator('.js-plotly-plot')).toBeVisible();
  await noAppError();
});

test('compare shows two judges', async () => {
  await openTab('Compare');
  await expect(panel().getByTestId('stMetric')).toHaveCount(6);
});

test('High Courts, collegium and accuracy tabs render (SPEC 3, 4, 6)', async () => {
  await openTab('High Courts');
  await expect(panel().getByTestId('stDataFrame')).toBeVisible();
  await openTab('Collegium & vacancies');
  await expect(panel().getByTestId('stDataFrame')).toHaveCount(2);
  await openTab('Accuracy');
  await expect(panel().getByText('Read the numbers with these limits')).toBeVisible();
  await expect(panel().getByTestId('stDataFrame')).toHaveCount(2);
  await noAppError();
});

test('switching model recomputes without errors', async () => {
  await page.getByTestId('stSidebar').getByText('Decision trees').click();
  await openTab('Judge');
  await expect(panel().locator('.js-plotly-plot')).toBeVisible();
  await noAppError();
});

test('reload starts cleanly and no console errors', async () => {
  await page.reload();
  await expect(panel().getByText(/^\d{3} of \d{3} judges$/)).toBeVisible();
  expect(errors).toEqual([]);
});
