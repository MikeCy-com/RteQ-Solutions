export type EmailOutboxActionJob={kind:string;state:string;retryable?:boolean};

export function canManuallyRetryEmailJob(job:EmailOutboxActionJob|undefined,smtpConfigured:boolean){
 return smtpConfigured&&job?.kind==='notification'&&job.state==='dead'&&job.retryable===true;
}
