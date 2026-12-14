import { createContext } from 'react';
// Lets existing screens avoid double safe-area padding inside authenticated chrome.
export const CustomerChromeContext = createContext(false);
