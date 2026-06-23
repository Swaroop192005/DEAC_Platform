import { Injectable, signal } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Observable, timer, of } from 'rxjs';
import { catchError, switchMap, tap } from 'rxjs/operators';

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  expires_in_sec: number;
}

@Injectable({
  providedIn: 'root'
})
export class SsoService {
  private tokenUrl = 'https://ssodev.ril.com/gentoken/fetchToken';
  
  // Signals for reactive state
  accessToken = signal<string | null>(null);
  refreshToken = signal<string | null>(null);
  expiresIn = signal<number>(3594);
  isLoading = signal<boolean>(false);
  error = signal<string | null>(null);

  constructor(private http: HttpClient) {}

  initSsoFlow(): void {
    this.fetchToken().subscribe();
  }

  fetchToken(): Observable<TokenResponse | null> {
    this.isLoading.set(true);
    this.error.set(null);

    // Prepare headers according to authentication specification
    const headers = new HttpHeaders({
      'Accept': 'application/json',
      'X-Application-Code': 'RPMG~CRW'
    });

    return this.http.get<TokenResponse>(this.tokenUrl, { headers, withCredentials: true }).pipe(
      tap((response) => {
        console.log('SSO token fetched successfully');
        this.accessToken.set(response.access_token);
        this.refreshToken.set(response.refresh_token);
        this.expiresIn.set(response.expires_in_sec);
        this.isLoading.set(false);
        this.scheduleRefresh(response.expires_in_sec);
      }),
      catchError((err) => {
        console.warn('SSO token fetch failed (expected in local dev/outside RIL Network). Falling back to mock token. Error:', err.message);
        
        // Fallback mock token response for development
        const mockResponse: TokenResponse = {
          access_token: 'dev-opaque-sso-access-token-2081b00b',
          refresh_token: 'dev-opaque-sso-refresh-token-006ff972',
          expires_in_sec: 3594
        };
        this.accessToken.set(mockResponse.access_token);
        this.refreshToken.set(mockResponse.refresh_token);
        this.expiresIn.set(mockResponse.expires_in_sec);
        this.isLoading.set(false);
        this.scheduleRefresh(mockResponse.expires_in_sec);
        return of(mockResponse);
      })
    );
  }

  private scheduleRefresh(expiresInSec: number): void {
    // Refresh 5 minutes before expiration (or 30 seconds if expires_in is very small)
    const bufferSec = expiresInSec > 300 ? 300 : 30;
    const delay = Math.max(10, (expiresInSec - bufferSec)) * 1000;
    
    timer(delay).pipe(
      switchMap(() => {
        console.log('Triggering periodic SSO token refresh...');
        return this.fetchToken();
      })
    ).subscribe();
  }
}
