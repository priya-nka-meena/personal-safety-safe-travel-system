from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta
from tracking.models import TravelSession
from tracking.utils import finalize_session_summary


class Command(BaseCommand):
    help = 'End stale automatic sessions that have exceeded the hard time limit'

    def add_arguments(self, parser):
        parser.add_argument(
            '--hours',
            type=int,
            default=24,
            help='Hours after which an automatic session is considered stale (default: 24)'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be done without actually ending sessions'
        )

    def handle(self, *args, **options):
        hours = options['hours']
        dry_run = options['dry_run']
        
        threshold = timezone.now() - timedelta(hours=hours)
        
        # Find stale automatic sessions
        stale_sessions = TravelSession.objects.filter(
            status='ACTIVE',
            creation_mode='AUTOMATIC',
            started_at__lt=threshold
        )
        
        count = stale_sessions.count()
        
        if dry_run:
            self.stdout.write(
                self.style.WARNING(f'DRY RUN: Would end {count} stale automatic sessions')
            )
            for session in stale_sessions:
                self.stdout.write(
                    f'  - Session {session.id} for {session.student.username} '
                    f'(started {session.started_at})'
                )
        else:
            # Fetch stale sessions first for iteration
            stale_sessions_list = list(stale_sessions)
            
            # End each stale session individually and finalize summary
            updated_count = 0
            for session in stale_sessions_list:
                session.status = 'ENDED'
                session.ended_at = timezone.now()
                session.ended_reason = 'TIMEOUT'
                session.save()
                
                # Finalize session summary for consistency with normal session ending
                finalize_session_summary(session, force=True)
                updated_count += 1
            
            self.stdout.write(
                self.style.SUCCESS(f'Ended {updated_count} stale automatic sessions')
            )
            
            if updated_count > 0:
                self.stdout.write(
                    self.style.WARNING(
                        f'Sessions older than {hours} hours have been ended with reason TIMEOUT'
                    )
                )
