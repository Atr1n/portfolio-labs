import { createAsyncThunk, createSlice } from '@reduxjs/toolkit';
import type { ConfirmInput, Snapshot, Status } from '../../../domain/types.ts';
import { client } from '../../shared/lib/client.ts';
import { MatchError } from '../../../domain/reconciliation.ts';

export type Filter = 'all' | Status;
interface State {
  snapshot?: Snapshot;
  filter: Filter;
  query: string;
  selected?: string;
  busy: 'load' | 'scan' | 'confirm' | null;
  error?: string;
  notice?: string;
}

const start: State = { filter: 'all', query: '', busy: null };

export const loadWorkspace = createAsyncThunk('reconciliation/load', () => client.load());
export const scanWorkspace = createAsyncThunk('reconciliation/scan', () => client.scan());
export const saveMatch = createAsyncThunk('reconciliation/confirm', async (input: ConfirmInput, { dispatch }) => {
  try {
    return await client.confirm(input);
  } catch (error) {
    if (error instanceof MatchError && error.status === 409) await dispatch(loadWorkspace());
    throw error;
  }
});

const slice = createSlice({
  name: 'reconciliation',
  initialState: start,
  reducers: {
    changeFilter: (state, action: { payload: Filter }) => { state.filter = action.payload; },
    changeQuery: (state, action: { payload: string }) => { state.query = action.payload; },
    selectTransfer: (state, action: { payload: string }) => { state.selected = action.payload; },
    clearNotice: (state) => { state.notice = undefined; },
  },
  extraReducers: (builder) => {
    function accept(state: State, payload: Snapshot) {
      if (payload.revision >= (state.snapshot?.revision ?? 0)) state.snapshot = payload;
      state.busy = null;
      state.error = undefined;
    }
    builder
      .addCase(loadWorkspace.pending, (state) => { state.busy = 'load'; state.error = undefined; })
      .addCase(loadWorkspace.fulfilled, (state, action) => accept(state, action.payload))
      .addCase(loadWorkspace.rejected, (state, action) => { state.busy = null; state.error = action.error.message; })
      .addCase(scanWorkspace.pending, (state) => { state.busy = 'scan'; state.error = undefined; })
      .addCase(scanWorkspace.fulfilled, (state, action) => {
        accept(state, action.payload);
        state.notice = `Reconciliation complete. ${action.payload.records.length} transfers checked.`;
      })
      .addCase(scanWorkspace.rejected, (state, action) => { state.busy = null; state.error = action.error.message; })
      .addCase(saveMatch.pending, (state) => { state.busy = 'confirm'; state.error = undefined; })
      .addCase(saveMatch.fulfilled, (state, action) => {
        accept(state, action.payload);
        state.notice = `${action.meta.arg.transferId} matched to ${action.meta.arg.payoutId}.`;
      })
      .addCase(saveMatch.rejected, (state, action) => { state.busy = null; state.error = action.error.message; });
  },
});

export const { changeFilter, changeQuery, selectTransfer, clearNotice } = slice.actions;
export const reconciliationReducer = slice.reducer;
