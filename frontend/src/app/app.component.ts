import { Component, OnInit, OnDestroy, ViewChild, ElementRef, AfterViewChecked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Subject, Subscription, of } from 'rxjs';
import { debounceTime, distinctUntilChanged, switchMap, catchError } from 'rxjs/operators';

import { ApiService } from './services/api.service';
import { SsoService } from './services/sso.service';
import { NavigationTree, SearchResult, ExportItem } from './models/api.models';
import { NavNodeComponent } from './components/nav-node/nav-node.component';
import { MessageBubbleComponent, Message } from './components/message-bubble/message-bubble.component';
import { ExportModalComponent } from './components/export-modal/export-modal.component';
import { ConfirmModalComponent } from './components/confirm-modal/confirm-modal.component';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [
    FormsModule,
    NavNodeComponent,
    MessageBubbleComponent,
    ExportModalComponent,
    ConfirmModalComponent
  ],
  templateUrl: './app.component.html',
  styleUrls: ['./app.component.css']
})
export class AppComponent implements OnInit, OnDestroy, AfterViewChecked {
  @ViewChild('messagesContainer') private messagesContainer!: ElementRef;
  @ViewChild('chatInput') private chatInput!: ElementRef;

  // Session State
  sessionId = crypto.randomUUID();
  userId = 'demo_user';

  // Navigation State
  navTree: NavigationTree | null = null;
  navLoading = true;
  searchQuery = '';
  searchResults: SearchResult[] | null = null;
  searchLoading = false;
  selectedReportId: string | null = null;
  selectedReportName: string | null = null;
  breadcrumb: string[] = [];
  suggestions: string[] = [];
  pendingReportSelection: { reportId: string, reportName: string, ancestors: string[] } | null = null;
  isReportLoading = false;

  // Export Modal State
  showExportModal = false;
  exportFormat: 'pdf' | 'docx' | 'xlsx' = 'pdf';
  isExporting = false;

  // Chat Widget State
  messages: Message[] = [];
  inputValue = '';
  isLoading = false;
  isOnline = false;
  isWidgetOpen = false;
  isFullPage = false;
  loadingStatus = 'Thinking…';

  // Search Debouncer
  private searchSubject = new Subject<string>();
  private subscriptions = new Subscription();

  constructor(
    private apiService: ApiService,
    public ssoService: SsoService
  ) {}

  ngOnInit(): void {
    // 1. Initialize SSO authentication flow (token generation & auto refresh)
    this.ssoService.initSsoFlow();

    // 2. Load initial chat message
    this.messages = [this.getInitialWelcome()];

    // 3. Fetch Navigation Tree
    this.apiService.fetchNavigation().subscribe({
      next: (tree) => {
        this.navTree = tree;
        this.isOnline = true;
        this.navLoading = false;
      },
      error: () => {
        this.isOnline = false;
        this.navLoading = false;
      }
    });

    // 4. Configure debounced report search
    const searchSub = this.searchSubject.pipe(
      debounceTime(300),
      distinctUntilChanged(),
      switchMap(query => {
        const trimmed = query.trim();
        if (!trimmed) {
          this.searchResults = null;
          return of({ reports: [] as SearchResult[] });
        }
        this.searchLoading = true;
        return this.apiService.searchReports(trimmed).pipe(
          catchError(() => of({ reports: [] as SearchResult[] }))
        );
      })
    ).subscribe({
      next: (res) => {
        this.searchResults = res.reports;
        this.searchLoading = false;
      },
      error: () => {
        this.searchResults = [];
        this.searchLoading = false;
      }
    });

    this.subscriptions.add(searchSub);
  }

  ngOnDestroy(): void {
    this.subscriptions.unsubscribe();
  }

  ngAfterViewChecked(): void {
    this.scrollToBottom();
  }

  getInitialWelcome(): Message {
    return {
      id: 'welcome-message',
      role: 'assistant',
      content: "👋 Hello! I'm **DEAC** — your Dynamic Enterprise Analytics Copilot.\n\n" +
               "I can help you explore and analyze enterprise report data using natural language.\n\n" +
               "To get started, search for a report by typing its name or keyword (e.g. `Seat Ring` or `MTO`), " +
               "or type **List reports** to see the available options!",
      timestamp: new Date(),
      suggestions: ['List reports', 'Seat Ring']
    };
  }

  onSearchChange(value: string): void {
    this.searchSubject.next(value);
  }

  // Recursive navigation report selection handler
  onSelectNavReport(event: { id: string, name: string, ancestors: string[] }): void {
    this.handleSelectReport(event.id, event.name, event.ancestors);
  }

  handleSelectReport(reportId: string, reportName: string, ancestors: string[]): void {
    if (reportId === this.selectedReportId) return;

    if (this.selectedReportId) {
      // Trigger confirmation dialog
      this.pendingReportSelection = { reportId, reportName, ancestors };
    } else {
      this.executeSelectReport(reportId, reportName, ancestors);
    }
  }

  executeSelectReport(reportId: string, reportName: string, ancestors: string[]): void {
    this.selectedReportId = reportId;
    this.selectedReportName = reportName;
    this.breadcrumb = ancestors;
    this.isReportLoading = true;

    // Show dynamic chat feedback for long database loading operations
    const loadingMsg: Message = {
      id: 'loading-report-' + reportId,
      role: 'assistant',
      content: `⏳ Loading report **${reportName}**… Fetching schema from the RIL Oracle database. This may take up to a minute.`,
      timestamp: new Date()
    };
    this.messages.push(loadingMsg);

    this.apiService.selectReport(this.sessionId, this.userId, reportId, reportName).subscribe({
      next: (res) => {
        this.suggestions = res.suggestions || [];
        
        const systemMsg: Message = {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: res.message,
          timestamp: new Date(),
          suggestions: res.suggestions?.slice(0, 4)
        };
        
        // Remove loading message and append active response
        this.messages = this.messages.filter(m => m.id !== loadingMsg.id);
        this.messages.push(systemMsg);
        this.isReportLoading = false;
      },
      error: (err) => {
        const errMsg = err.message || String(err);
        const errorMsg: Message = {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: `⚠️ **Could not load report "${reportName}".**\n\n` +
                   `The RIL Oracle database returned an error for this report (ID: ${reportId}).\n\n` +
                   `**Details:** ${errMsg}\n\n` +
                   `This usually means:\n` +
                   `• The report may not be available in the current gateway environment\n` +
                   `• Your access token may not have permission for this report\n` +
                   `• The Oracle database returned an internal error\n\n` +
                   `Please try a different report or contact your RIL administrator.`,
          timestamp: new Date(),
          isError: true
        };

        this.messages = this.messages.filter(m => m.id !== loadingMsg.id);
        this.messages.push(errorMsg);
        
        // Reset selected report on failure
        this.selectedReportId = null;
        this.selectedReportName = null;
        this.isReportLoading = false;
      }
    });
  }

  cancelReportSwitch(): void {
    this.pendingReportSelection = null;
  }

  confirmReportSwitch(): void {
    if (this.pendingReportSelection) {
      const { reportId, reportName, ancestors } = this.pendingReportSelection;
      this.messages = []; // Clear chat history
      this.executeSelectReport(reportId, reportName, ancestors);
      this.pendingReportSelection = null;
    }
  }

  handleSend(text?: string): void {
    const msg = (text !== undefined ? text : this.inputValue).trim();
    if (!msg || this.isLoading) return;

    const userMessage: Message = {
      id: crypto.randomUUID(),
      role: 'user',
      content: msg,
      timestamp: new Date()
    };
    this.messages.push(userMessage);
    this.inputValue = '';
    this.isLoading = true;
    this.loadingStatus = 'Reading your question…';

    // Reset height of chat input
    if (this.chatInput) {
      this.chatInput.nativeElement.style.height = 'auto';
    }

    // Cycle through descriptive status messages while waiting
    const statusSteps = [
      'Reading your question…',
      'Understanding intent…',
      'Building query plan…',
      'Running analytics…',
      'Summarising results…',
    ];
    let stepIdx = 0;
    const stepTimer = setInterval(() => {
      stepIdx = Math.min(stepIdx + 1, statusSteps.length - 1);
      this.loadingStatus = statusSteps[stepIdx];
    }, 2200);

    this.apiService.sendChatMessage(this.sessionId, this.userId, msg).subscribe({
      next: (response) => {
        clearInterval(stepTimer);
        if (response.selected_report_id) {
          this.selectedReportId = response.selected_report_id;
          this.selectedReportName = response.selected_report_name || response.selected_report_id;
        }

        const assistantMessage: Message = {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: response.message,
          timestamp: new Date(),
          result: response.result,
          suggestions: response.suggestions,
          isError: response.message.includes('⚠️'),
          intent: response.intent,
          reportCatalog: response.report_catalog,
        };
        this.messages.push(assistantMessage);
        this.isLoading = false;
      },
      error: () => {
        clearInterval(stepTimer);
        const errorMsg: Message = {
          id: crypto.randomUUID(),
          role: 'assistant',
          content: `⚠️ **Connection error.** The backend is not reachable. ` +
                   `Please ensure the backend server is running on port 8005.`,
          timestamp: new Date(),
          isError: true
        };
        this.messages.push(errorMsg);
        this.isLoading = false;
      }
    });
  }

  handleKeyDown(event: KeyboardEvent): void {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      this.handleSend();
    }
  }

  handleInputChange(event: Event): void {
    const target = event.target as HTMLTextAreaElement;
    target.style.height = 'auto';
    target.style.height = Math.min(target.scrollHeight, 120) + 'px';
  }

  // Trigger export dropdown flow
  private triggerFileDownload(fileUrl: string): void {
    const a = document.createElement('a');
    a.href = fileUrl;
    a.download = '';
    a.rel = 'noopener noreferrer';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }

  handleExport(event?: { format: 'pdf' | 'docx' | 'xlsx', messageId: string }): void {
    const exportableMessages = this.messages.filter(m => m.role === 'assistant' && m.result);
    if (exportableMessages.length === 0) {
      alert('No query results to export. Run a query first.');
      return;
    }

    // 1. Single message bubble item export
    if (event) {
      const msg = exportableMessages.find(m => m.id === event.messageId);
      if (msg && msg.result) {
        this.isExporting = true;
        const items: ExportItem[] = [{ query: msg.content.slice(0, 120), result: msg.result }];
        this.apiService.requestExport(this.sessionId, event.format, items).subscribe({
          next: (res) => {
            this.triggerFileDownload(res.file_url);
            this.isExporting = false;
          },
          error: (err) => {
            const detail = err?.error?.detail || 'Please try again.';
            alert(`Export failed: ${detail}`);
            this.isExporting = false;
          }
        });
      }
      return;
    }

    // 2. Instant single item export from header
    if (exportableMessages.length === 1) {
      this.isExporting = true;
      const msg = exportableMessages[0];
      const items: ExportItem[] = [{ query: msg.content.slice(0, 120), result: msg.result! }];
      this.apiService.requestExport(this.sessionId, 'pdf', items).subscribe({
        next: (res) => {
          this.triggerFileDownload(res.file_url);
          this.isExporting = false;
        },
        error: (err) => {
          const detail = err?.error?.detail || 'Please try again.';
          alert(`Export failed: ${detail}`);
          this.isExporting = false;
        }
      });
      return;
    }

    // 3. Multi-selection modal trigger
    this.exportFormat = 'pdf';
    this.showExportModal = true;
  }

  confirmMultiExport(event: { format: 'pdf' | 'docx' | 'xlsx', selectedIndices: number[] }): void {
    const exportableMessages = this.messages.filter(m => m.role === 'assistant' && m.result);
    const items: ExportItem[] = event.selectedIndices.map(idx => {
      const msg = exportableMessages[idx];
      const msgIdx = this.messages.indexOf(msg);
      const userMsg = msgIdx > 0 ? this.messages[msgIdx - 1] : null;
      const query = userMsg?.role === 'user' ? userMsg.content.slice(0, 120) : `Query ${idx + 1}`;
      return { query, result: msg.result! };
    });

    this.isExporting = true;
    this.apiService.requestExport(this.sessionId, event.format, items).subscribe({
      next: (res) => {
        this.triggerFileDownload(res.file_url);
        this.showExportModal = false;
        this.isExporting = false;
      },
      error: (err) => {
        const detail = err?.error?.detail || 'Please try again.';
        alert(`Export failed: ${detail}`);
        this.isExporting = false;
      }
    });
  }

  cancelMultiExport(): void {
    this.showExportModal = false;
  }

  resetChatAndReport(): void {
    this.messages = [this.getInitialWelcome()];
    this.selectedReportId = null;
    this.selectedReportName = null;
    this.suggestions = [];
    this.breadcrumb = [];
  }

  toggleWidget(): void {
    this.isWidgetOpen = !this.isWidgetOpen;
    if (!this.isWidgetOpen) this.isFullPage = false;
  }

  toggleFullPage(): void {
    this.isFullPage = !this.isFullPage;
  }

  private scrollToBottom(): void {
    try {
      if (this.messagesContainer) {
        this.messagesContainer.nativeElement.scrollTop = this.messagesContainer.nativeElement.scrollHeight;
      }
    } catch {
      // Ignore scroll failures
    }
  }
}
