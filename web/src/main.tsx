import { render } from 'preact';
import { App } from './app';
import { StudioBridge } from './bridge';
import { startTheme } from './theme';

StudioBridge.init({ appId: 'clients' });
startTheme();
render(<App />, document.getElementById('app')!);
