import { Phone, PhoneIncoming, PhoneMissed, PhoneOutgoing } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { callLog } from "@/lib/data";
import { cn } from "@/lib/utils";

function DirectionIcon({ direction, status }: { direction: string; status: string }) {
    if (status === "missed") return <PhoneMissed className="h-4 w-4 text-rose-500" />;
    if (direction === "inbound") return <PhoneIncoming className="h-4 w-4 text-emerald-600" />;
    return <PhoneOutgoing className="h-4 w-4 text-cyan-600" />;
}

export default function CallsPage() {
    return (
        <>
            <PageHeader
                title="Calls"
                description="Inbound and outbound call log across all Twilio numbers. Click-to-call available for contacts with a phone channel."
                action={{ label: "New call", icon: Phone }}
            />

            <Card>
                <CardHeader>
                    <CardTitle>Recent calls</CardTitle>
                </CardHeader>
                <div className="divide-y">
                    {callLog.map((call, i) => (
                        <div key={i} className="flex items-center gap-4 px-6 py-3">
                            <DirectionIcon direction={call.direction} status={call.status} />
                            <div className="min-w-0 flex-1">
                                <p className="truncate text-sm font-semibold">{call.name}</p>
                                <p className="truncate text-xs text-muted-foreground">{call.number}</p>
                            </div>
                            <div className="hidden text-xs text-muted-foreground sm:block">{call.duration}</div>
                            <div className="hidden text-xs text-muted-foreground sm:block">{call.agent}</div>
                            <Badge
                                tone={
                                    call.status === "missed"
                                        ? "rose"
                                        : call.status === "completed"
                                            ? "emerald"
                                            : "slate"
                                }
                            >
                                {call.status}
                            </Badge>
                            <span className="text-xs text-muted-foreground">{call.time}</span>
                            <Button variant="outline" size="sm">
                                <Phone className="h-3 w-3" />
                                Call back
                            </Button>
                        </div>
                    ))}
                </div>
            </Card>
        </>
    );
}
