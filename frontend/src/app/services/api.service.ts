import { Injectable } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../../environments/environment';
import { SsoService } from './sso.service';
import {
  NavigationTree,
  ChatResponse,
  SelectReportResponse,
  ReportSchema,
  ExportItem,
  ExportResponse,
  SearchResult,
  HealthResponse
} from '../models/api.models';

@Injectable({
  providedIn: 'root'
})
export class ApiService {
  // Use blank/relative path for proxy during local development, or fallback to environment.apiUrl
  private get apiBase(): string {
    return environment.production ? environment.apiUrl : '';
  }

  constructor(
    private http: HttpClient,
    private ssoService: SsoService
  ) {}

  /**
   * Helper to build request options, attaching the current SSO token in Authorization header
   */
  private getHttpOptions(headers: Record<string, string> = {}) {
    const token = this.ssoService.accessToken();
    const headersMap: Record<string, string> = {
      'Content-Type': 'application/json',
      ...headers
    };
    if (token) {
      headersMap['Authorization'] = `Bearer ${token}`;
    }
    return {
      headers: new HttpHeaders(headersMap)
    };
  }

  fetchNavigation(): Observable<NavigationTree> {
    return this.http.get<NavigationTree>(
      `${this.apiBase}/api/navigation`,
      this.getHttpOptions()
    );
  }

  sendChatMessage(
    sessionId: string,
    userId: string,
    message: string
  ): Observable<ChatResponse> {
    return this.http.post<ChatResponse>(
      `${this.apiBase}/api/chat`,
      { session_id: sessionId, user_id: userId, message },
      this.getHttpOptions()
    );
  }

  selectReport(
    sessionId: string,
    userId: string,
    reportId: string,
    reportName: string,
    domain?: string,
    subdomain?: string
  ): Observable<SelectReportResponse> {
    return this.http.post<SelectReportResponse>(
      `${this.apiBase}/api/chat/select-report`,
      {
        session_id: sessionId,
        user_id: userId,
        report_id: reportId,
        report_name: reportName,
        domain,
        subdomain
      },
      this.getHttpOptions()
    );
  }

  fetchReportMetadata(reportId: string): Observable<ReportSchema> {
    return this.http.get<ReportSchema>(
      `${this.apiBase}/api/reports/${reportId}/metadata`,
      this.getHttpOptions()
    );
  }

  fetchSuggestions(reportId: string): Observable<{ questions: string[] }> {
    return this.http.get<{ questions: string[] }>(
      `${this.apiBase}/api/reports/${reportId}/suggestions`,
      this.getHttpOptions()
    );
  }

  requestExport(
    sessionId: string,
    format: 'pdf' | 'docx' | 'xlsx',
    items?: ExportItem[]
  ): Observable<ExportResponse> {
    const payload: Record<string, any> = {
      session_id: sessionId,
      format
    };
    if (items) {
      payload['items'] = items;
    }
    return this.http.post<ExportResponse>(
      `${this.apiBase}/api/export`,
      payload,
      this.getHttpOptions()
    );
  }

  searchReports(query: string): Observable<{ reports: SearchResult[] }> {
    return this.http.get<{ reports: SearchResult[] }>(
      `${this.apiBase}/api/navigation/search?q=${encodeURIComponent(query)}`,
      this.getHttpOptions()
    );
  }

  checkHealth(): Observable<HealthResponse> {
    return this.http.get<HealthResponse>(
      `${this.apiBase}/api/health`,
      this.getHttpOptions()
    );
  }
}
