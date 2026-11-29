# admin_dashboard.py
# Admin Dashboard для анализа метрик и аналитики
# Version: 0.25.0

from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
from event_tracker import get_tracker, get_analytics


class AdminDashboard:
    """Полный admin dashboard для анализа бота"""
    
    def __init__(self):
        self.tracker = get_tracker()
        self.analytics = get_analytics()
    
    def get_dashboard_metrics(self, hours: int = 24) -> Dict:
        """Получить все метрики для dashboard"""
        return {
            "timestamp": datetime.now().isoformat(),
            "period_hours": hours,
            "overview": self._get_overview(hours),
            "engagement": self._get_engagement_metrics(hours),
            "events": self._get_event_breakdown(hours),
            "top_users": self._get_top_users(hours),
            "user_journeys": self._get_journey_analysis(hours),
            "ai_performance": self._get_ai_performance(hours),
            "feature_usage": self._get_feature_usage(hours),
            "retention": self._get_retention_metrics(hours),
        }
    
    def _get_overview(self, hours: int) -> Dict:
        """DAU, MAU и общие метрики"""
        stats = self.tracker.get_stats(hours=hours)
        
        return {
            "dau": stats.get("unique_users", 0),
            "total_events": stats.get("total_events", 0),
            "average_events_per_user": round(
                stats.get("total_events", 0) / max(stats.get("unique_users", 1), 1), 2
            ),
            "events_per_hour": round(
                stats.get("total_events", 0) / max(hours, 1), 2
            ),
        }
    
    def _get_engagement_metrics(self, hours: int) -> Dict:
        """Engagement rate по разным сегментам"""
        stats = self.tracker.get_stats(hours=hours)
        events_by_type = stats.get("by_type", {})
        total_events = max(stats.get("total_events", 0), 1)
        
        return {
            "learning_engagement": round(
                (events_by_type.get("user_education", 0) + 
                 events_by_type.get("user_teach", 0)) / total_events * 100, 2
            ),
            "analysis_engagement": round(
                events_by_type.get("user_analyze", 0) / total_events * 100, 2
            ),
            "quest_engagement": round(
                events_by_type.get("user_quest_start", 0) + events_by_type.get("user_quest_complete", 0) / total_events * 100, 2
            ),
            "feedback_rate": round(
                (events_by_type.get("user_feedback", 0) + 
                 events_by_type.get("user_clarify", 0)) / 
                max(events_by_type.get("user_analyze", 1), 1) * 100, 2
            ),
        }
    
    def _get_event_breakdown(self, hours: int) -> Dict:
        """Подробный breakdown всех событий"""
        stats = self.tracker.get_stats(hours=hours)
        events_by_type = stats.get("events_by_type", {})
        total = max(stats.get("total_events", 0), 1)
        
        breakdown = {}
        for event_type, count in events_by_type.items():
            breakdown[event_type] = {
                "count": count,
                "percentage": round(count / total * 100, 2),
            }
        
        return breakdown
    
    def _get_top_users(self, hours: int, limit: int = 5) -> List[Dict]:
        """Топ активных пользователей из того же источника, что и остальная аналитика."""
        stats = self.tracker.get_stats(hours=hours)
        return [
            {
                "user_id": item["user_id"],
                "event_count": item["events"],
                "rank": rank,
            }
            for rank, item in enumerate(stats.get("top_users", [])[:limit], start=1)
        ]
    
    def _get_journey_analysis(self, hours: int) -> Dict:
        """Анализ последовательностей событий пользователей за период."""
        try:
            journeys = self.tracker.get_user_journeys(hours=hours)
            if not journeys:
                return {
                    "total_journeys": 0,
                    "most_common_paths": [],
                    "average_journey_length": 0,
                }

            return {
                "total_journeys": len(journeys),
                "most_common_paths": self._analyze_common_paths(journeys),
                "average_journey_length": round(
                    sum(len(journey) for journey in journeys) / len(journeys), 2
                ),
            }
        except Exception as e:
            return {"error": str(e)}
    
    def _analyze_common_paths(self, journeys: List[List]) -> List[Dict]:
        """Найти самые частые пути пользователя"""
        if not journeys:
            return []
        
        # Преобразуем в строки для подсчета
        path_counts = {}
        for journey in journeys:
            path_str = " → ".join(journey)
            path_counts[path_str] = path_counts.get(path_str, 0) + 1
        
        # Сортируем и берем топ 3
        top_paths = sorted(path_counts.items(), key=lambda x: x[1], reverse=True)[:3]
        
        return [
            {
                "path": path,
                "count": count,
                "percentage": round(count / sum(path_counts.values()) * 100, 2),
            }
            for path, count in top_paths
        ]
    
    def _get_ai_performance(self, hours: int) -> Dict:
        """Статистика AI по фактическим событиям трекера."""
        try:
            ai_perf = self.analytics.get_ai_performance(hours=hours)
            return {
                "total_requests": ai_perf.get("total_requests", 0),
                "successes": ai_perf.get("successes", 0),
                "errors": ai_perf.get("errors", 0),
                "timeouts": ai_perf.get("timeouts", 0),
                "success_rate": ai_perf.get("success_rate", 0),
                "average_duration_seconds": round(ai_perf.get("avg_duration", 0) or 0, 3),
            }
        except Exception as e:
            return {"error": str(e)}
    
    def _get_feature_usage(self, hours: int) -> Dict:
        """Использование разных фич"""
        stats = self.tracker.get_stats(hours=hours)
        events_by_type = stats.get("events_by_type", {})
        
        features = {
            "learning": {
                "name": "📚 Learning System",
                "events": events_by_type.get("user_education", 0) + 
                         events_by_type.get("user_teach", 0),
            },
            "news_analysis": {
                "name": "📰 News Analysis",
                "events": events_by_type.get("user_analyze", 0),
            },
            "quests": {
                "name": "🎯 Daily Quests",
                "events": events_by_type.get("user_quest", 0),
            },
            "feedback": {
                "name": "👍 Feedback System",
                "events": events_by_type.get("user_feedback", 0) + 
                         events_by_type.get("user_clarify", 0),
            },
            "profile": {
                "name": "👤 Profile/Stats",
                "events": events_by_type.get("user_profile_view", 0),
            },
        }
        
        return features
    
    def _get_retention_metrics(self, hours: int) -> Dict:
        """Метрики активности за 1 час, 24 часа и 7 дней."""
        try:
            events = self.tracker.get_events(hours=24 * 7, limit=100000)
            now = datetime.now()
            cutoffs = {
                "active_1h": now - timedelta(hours=1),
                "active_24h": now - timedelta(hours=24),
                "active_7d": now - timedelta(days=7),
            }
            active_users = {key: set() for key in cutoffs}

            for event in events:
                user_id = event.get("user_id")
                timestamp = event.get("timestamp")
                if user_id is None or not timestamp:
                    continue
                try:
                    event_time = datetime.fromisoformat(timestamp)
                except (TypeError, ValueError):
                    continue
                for key, cutoff in cutoffs.items():
                    if event_time >= cutoff:
                        active_users[key].add(user_id)

            users_1h = len(active_users["active_1h"])
            users_24h = len(active_users["active_24h"])
            users_7d = len(active_users["active_7d"])
            return {
                "active_1h": users_1h,
                "active_24h": users_24h,
                "active_7d": users_7d,
                "retention_24h": round(users_24h / max(users_7d, 1) * 100, 2),
            }
        except Exception as e:
            return {"error": str(e)}
    
    def format_dashboard_for_telegram(self, metrics: Dict) -> str:
        """Отформатировать метрики для Telegram"""
        overview = metrics.get("overview", {})
        engagement = metrics.get("engagement", {})
        events = metrics.get("events", {})
        top_users = metrics.get("top_users", [])
        ai_perf = metrics.get("ai_performance", {})
        features = metrics.get("feature_usage", {})
        
        text = (
            "<b>📊 RVX ADMIN DASHBOARD v0.25.0</b>\n"
            "<b>═════════════════════════════════════</b>\n\n"
            
            "<b>📈 OVERVIEW (за {hours}ч):</b>\n"
            f"  • DAU: <b>{overview.get('dau', 0)}</b> пользователей\n"
            f"  • Events: <b>{overview.get('total_events', 0)}</b> всего\n"
            f"  • Per user: <b>{overview.get('average_events_per_user', 0)}</b> events/user\n"
            f"  • Per hour: <b>{overview.get('events_per_hour', 0)}</b> events/hour\n\n"
            
            "<b>💬 ENGAGEMENT:</b>\n"
            f"  • Learning: <b>{engagement.get('learning_engagement', 0)}%</b>\n"
            f"  • Analysis: <b>{engagement.get('analysis_engagement', 0)}%</b>\n"
            f"  • Quests: <b>{engagement.get('quest_engagement', 0)}%</b>\n"
            f"  • Feedback: <b>{engagement.get('feedback_rate', 0)}%</b>\n\n"
            
            "<b>🎯 EVENT BREAKDOWN:</b>\n"
        ).format(hours=metrics.get("period_hours", 24))
        
        # События
        for event_type, data in events.items():
            text += f"  • {event_type}: {data['count']} ({data['percentage']}%)\n"
        
        text += "\n<b>🏆 TOP USERS:</b>\n"
        for user in top_users[:5]:
            text += f"  #{user.get('rank', '?')} User {user.get('user_id', '?')}: {user.get('event_count', 0)} events\n"
        
        text += f"\n<b>🤖 AI PERFORMANCE:</b>\n"
        text += f"  • Requests: <b>{ai_perf.get('total_requests', 0)}</b>\n"
        text += f"  • Successful: <b>{ai_perf.get('successes', 0)}</b>\n"
        text += f"  • Errors / timeouts: <b>{ai_perf.get('errors', 0)} / {ai_perf.get('timeouts', 0)}</b>\n"
        text += f"  • Success rate: <b>{ai_perf.get('success_rate', 0)}%</b>\n"
        text += f"  • Avg duration: <b>{ai_perf.get('average_duration_seconds', 0)}s</b>\n"
        
        text += "\n<b>📱 FEATURE USAGE:</b>\n"
        for feature_key, feature_data in features.items():
            text += f"  • {feature_data['name']}: {feature_data['events']} uses\n"
        
        text += "\n<b>═════════════════════════════════════</b>\n"
        text += f"<i>Generated: {metrics.get('timestamp', 'unknown')}</i>"
        
        return text


def get_admin_dashboard() -> AdminDashboard:
    """Получить singleton instance Admin Dashboard"""
    if not hasattr(get_admin_dashboard, '_instance'):
        get_admin_dashboard._instance = AdminDashboard()
    return get_admin_dashboard._instance
