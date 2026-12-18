import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import './index.css';
import { currentUnit } from './units';

// O tema (cores) segue a unidade: ver os tokens em index.css.
document.documentElement.dataset.unit = currentUnit.id;
document
  .querySelector('meta[name="theme-color"]')
  ?.setAttribute('content', currentUnit.id === 'apj' ? '#170B18' : '#0C0C0E');

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
