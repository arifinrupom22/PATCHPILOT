import axios, { AxiosError } from 'axios';
import type {
  RepositoryInfo, RepositoryListItem, GraphData, FileInfo,
  ImpactSummary, ArchitectureInsights, HealthResponse,
} from '../types/api';

// In development Vite proxies /api to localhost:8000. On Render the frontend
// is a separate static service, so VITE_API_BASE_URL points at the API service.
const BASE = `${(import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')}/api`;

const client = axios.create({
  baseURL: BASE,
  timeout: 60000,
  headers: { 'Content-Type': 'application/json' },
});

function handleError(err: unknown): never {
  if (err instanceof AxiosError) {
    const detail = err.response?.data?.detail ?? err.message;
    throw new Error(detail);
  }
  throw err;
}

export const api = {
  async health(): Promise<HealthResponse> {
    try {
      const r = await client.get('/health');
      return r.data;
    } catch (e) { return handleError(e); }
  },

  async listRepositories(): Promise<RepositoryListItem[]> {
    try {
      const r = await client.get('/repositories');
      return r.data;
    } catch (e) { return handleError(e); }
  },

  async getRepository(repoId: string): Promise<RepositoryInfo> {
    try {
      const r = await client.get(`/repositories/${repoId}`);
      return r.data;
    } catch (e) { return handleError(e); }
  },

  async uploadZip(file: File, onProgress?: (pct: number) => void): Promise<RepositoryInfo> {
    const formData = new FormData();
    formData.append('file', file);
    try {
      const r = await client.post('/repositories/upload', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
        onUploadProgress: (e) => {
          if (e.total && onProgress) onProgress(Math.round((e.loaded / e.total) * 100));
        },
      });
      return r.data;
    } catch (e) { return handleError(e); }
  },

  async loadDemo(): Promise<RepositoryInfo> {
    try {
      const r = await client.post('/repositories/demo');
      return r.data;
    } catch (e) { return handleError(e); }
  },

  async getGraph(repoId: string): Promise<GraphData> {
    try {
      const r = await client.get(`/repositories/${repoId}/graph`);
      return r.data;
    } catch (e) { return handleError(e); }
  },

  async listFiles(repoId: string): Promise<FileInfo[]> {
    try {
      const r = await client.get(`/repositories/${repoId}/files`);
      return r.data;
    } catch (e) { return handleError(e); }
  },

  async getFile(repoId: string, fileId: string): Promise<FileInfo> {
    try {
      const r = await client.get(`/repositories/${repoId}/files/${encodeURIComponent(fileId)}`);
      return r.data;
    } catch (e) { return handleError(e); }
  },

  async computeImpact(repoId: string, fileId: string): Promise<ImpactSummary> {
    try {
      const r = await client.post(`/repositories/${repoId}/impact`, { file_id: fileId });
      return r.data;
    } catch (e) { return handleError(e); }
  },

  async getInsights(repoId: string): Promise<ArchitectureInsights> {
    try {
      const r = await client.get(`/repositories/${repoId}/insights`);
      return r.data;
    } catch (e) { return handleError(e); }
  },

  async getReport(repoId: string, fileId?: string): Promise<unknown> {
    try {
      const params = fileId ? `?file_id=${encodeURIComponent(fileId)}` : '';
      const r = await client.get(`/repositories/${repoId}/report${params}`);
      return r.data;
    } catch (e) { return handleError(e); }
  },
};
