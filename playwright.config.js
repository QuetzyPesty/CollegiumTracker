const { defineConfig } = require('@playwright/test');

// A throwaway port, so tests never collide with the app on its registered port.
const port = process.env.PORT || 3917;

module.exports = defineConfig({
  testDir: './tests',
  testMatch: '*.spec.js',
  timeout: 60000,
  expect: { timeout: 20000 },
  use: { baseURL: `http://localhost:${port}`, viewport: { width: 1400, height: 900 } },
  webServer: {
    command: `.venv/bin/streamlit run app.py --server.port ${port} --server.headless true`,
    url: `http://localhost:${port}/_stcore/health`,
    reuseExistingServer: false,
  },
});
