# PropertyChat API Documentation (Property-Wise Direct Chat)

The `PropertyChat` module implements real-time, two-way marketplace chat connecting **Buyers** directly with **Owners**, **Builders**, and **Builder Agents**.

---

## 1. Core Endpoints

### 1.1 Initiate Chat / Send Message
**Endpoint:** `POST /api/chat/send-message/` (alias `/api/chat/initiate/`, `/api/buyer/chat/send-message/`)  
**Auth:** Required (Bearer Token)  
**Description:** When a buyer clicks "Send Message" on any property listing or builder project. If a conversation already exists between the buyer and property, it reopens the active thread and appends the new message. If no message is provided, it automatically dispatches a dynamic, contextual greeting message.

**Request Payload:**
```json
{
  "property_id": "LST0101260001",
  "message": "Hi, is this flat available for inspection this Sunday?"
}
```
*Aliases accepted:* `propertyId`, `listing_id`, `listingId`, `project_id`, `projectId`.

**Dynamic Message Auto-Generation (if `message` is empty/omitted):**
> *"Hi, I am [Buyer Name]. I am interested in your property '[Title]' (Ref: [ID]) in [Locality, City]. Could you please share more details and site visit availability?"*

**Response (HTTP 201 Created):**
```json
{
  "message": "Message sent successfully.",
  "is_new_thread": true,
  "thread": {
    "thread_id": "th_6587638027a5456f",
    "property_id": "LST0101260001",
    "property_type": "LISTING",
    "status": "ACTIVE",
    "property": {
      "property_id": "LST0101260001",
      "property_type": "LISTING",
      "title": "Spacious 3 BHK in Patia",
      "price": "₹ 75 Lakh",
      "image": "/media/listings/img.jpg",
      "city": "Bhubaneswar",
      "locality": "Patia"
    },
    "counterpart": {
      "id": 4,
      "user_id": "OW0101260001",
      "name": "Suresh Owner",
      "role": "OWNER",
      "role_label": "Owner",
      "phone": "9876543211",
      "email": "suresh@example.com"
    },
    "unread_count": 0,
    "created_at": "2026-10-15T10:38:00Z",
    "updated_at": "2026-10-15T10:38:00Z",
    "messages": [
      {
        "id": 1,
        "sender_id": 12,
        "sender_name": "Vikram Buyer",
        "sender_role": "BUYER",
        "is_me": true,
        "text": "Hi, I am Vikram Buyer. I am interested in your property \"Spacious 3 BHK in Patia\" (Ref: LST0101260001) in Patia, Bhubaneswar. Could you please share more details and site visit availability?",
        "attachment_url": "",
        "is_system_generated": true,
        "is_read": false,
        "read_at": null,
        "created_at": "2026-10-15T10:38:00Z",
        "formatted_time": "10:38 AM"
      }
    ]
  },
  "latest_message": {
    "id": 1,
    "sender_id": 12,
    "sender_name": "Vikram Buyer",
    "sender_role": "BUYER",
    "is_me": true,
    "text": "...",
    "attachment_url": "",
    "is_system_generated": true,
    "is_read": false,
    "read_at": null,
    "created_at": "2026-10-15T10:38:00Z",
    "formatted_time": "10:38 AM"
  }
}
```

---

### 1.2 "My Chat" Property-Wise Overview
**Endpoints:**
- Unified: `GET /api/chat/my-chats/` (alias `/api/chat/`, `/api/my-chat/`)
- Buyer: `GET /api/buyer/chat/` (alias `/api/buyer/my-chats/`)
- Owner: `GET /api/owner/chat/` (alias `/api/owner/my-chats/`)
- Builder: `GET /api/builder/chat/` (alias `/api/builder/my-chats/`)
- Builder Agent: `GET /api/builder-agent/chat/` (alias `/api/builder-agent/my-chats/`)

**Query Parameters:**
- `tab`: `buying` or `selling` (defaults automatically based on user's active role: `BUYER` defaults to `buying`, `OWNER`/`BUILDER`/`BUILDER_AGENT` default to `selling`).
- `property_id`: optional filter to retrieve threads for a single property.

**Response (HTTP 200 OK):**
```json
{
  "user_role": "OWNER",
  "active_tab": "selling",
  "total_unread_count": 3,
  "properties_count": 2,
  "properties": [
    {
      "property_id": "LST0101260001",
      "property_type": "LISTING",
      "property_title": "Spacious 3 BHK in Patia",
      "property_price": "₹ 75 Lakh",
      "property_image": "/media/listings/img.jpg",
      "city": "Bhubaneswar",
      "locality": "Patia",
      "seller_role": "OWNER",
      "seller_name": "Suresh Owner",
      "total_unread": 2,
      "total_threads": 2,
      "latest_activity": "2026-10-15T10:38:00Z",
      "threads": [
        {
          "thread_id": "th_6587638027a5456f",
          "status": "ACTIVE",
          "unread_count": 2,
          "created_at": "2026-10-15T10:38:00Z",
          "updated_at": "2026-10-15T10:40:00Z",
          "last_message": {
            "text": "When is a good time for a site visit?",
            "is_me": false,
            "sender_id": 12,
            "sender_name": "Vikram Buyer",
            "created_at": "2026-10-15T10:40:00Z"
          },
          "buyer": {
            "id": 12,
            "user_id": "BU0101260001",
            "name": "Vikram Buyer",
            "phone": "9876543210",
            "email": "vikram@example.com"
          },
          "seller": {
            "id": 4,
            "user_id": "OW0101260001",
            "name": "Suresh Owner",
            "role": "OWNER",
            "role_label": "Owner",
            "phone": "9876543211"
          }
        }
      ]
    }
  ]
}
```

---

### 1.3 Thread Conversation History
**Endpoint:** `GET /api/chat/threads/<thread_id>/`  
**Auth:** Required (must be participant or admin)  
**Query Parameters:**
- `mark_read`: `true` (default) or `false`. When `true`, automatically clears unread badges for the requesting user.

**Response (HTTP 200 OK):**
```json
{
  "thread_id": "th_6587638027a5456f",
  "property_id": "LST0101260001",
  "property_type": "LISTING",
  "status": "ACTIVE",
  "property": {
    "property_id": "LST0101260001",
    "title": "Spacious 3 BHK in Patia",
    "price": "₹ 75 Lakh",
    "image": "/media/listings/img.jpg",
    "city": "Bhubaneswar",
    "locality": "Patia"
  },
  "counterpart": {
    "id": 12,
    "user_id": "BU0101260001",
    "name": "Vikram Buyer",
    "role": "BUYER",
    "role_label": "Buyer",
    "phone": "9876543210",
    "email": "vikram@example.com"
  },
  "unread_count": 0,
  "created_at": "2026-10-15T10:38:00Z",
  "updated_at": "2026-10-15T10:42:00Z",
  "messages": [
    {
      "id": 1,
      "sender_id": 12,
      "sender_name": "Vikram Buyer",
      "sender_role": "BUYER",
      "is_me": false,
      "text": "Hi, I am Vikram Buyer. I am interested...",
      "attachment_url": "",
      "is_system_generated": true,
      "is_read": true,
      "read_at": "2026-10-15T10:41:00Z",
      "created_at": "2026-10-15T10:38:00Z",
      "formatted_time": "10:38 AM"
    },
    {
      "id": 2,
      "sender_id": 4,
      "sender_name": "Suresh Owner",
      "sender_role": "OWNER",
      "is_me": true,
      "text": "Hello Vikram! The property is available. You can visit tomorrow between 4 PM and 6 PM.",
      "attachment_url": "",
      "is_system_generated": false,
      "is_read": true,
      "read_at": "2026-10-15T10:42:00Z",
      "created_at": "2026-10-15T10:42:00Z",
      "formatted_time": "10:42 AM"
    }
  ]
}
```

---

### 1.4 Send Message / Reply in Thread
**Endpoint:** `POST /api/chat/threads/<thread_id>/messages/` (alias `.../reply/`)  
**Auth:** Required (must be participant or admin)  
**Request Payload:**
```json
{
  "message": "Sounds great! I will be there at 4:30 PM. Please send the exact location pin.",
  "attachment_url": ""
}
```

**Response (HTTP 201 Created):**
```json
{
  "message": "Reply sent successfully.",
  "data": {
    "id": 3,
    "sender_id": 12,
    "sender_name": "Vikram Buyer",
    "sender_role": "BUYER",
    "is_me": true,
    "text": "Sounds great! I will be there at 4:30 PM. Please send the exact location pin.",
    "attachment_url": "",
    "is_system_generated": false,
    "is_read": false,
    "read_at": null,
    "created_at": "2026-10-15T10:45:00Z",
    "formatted_time": "10:45 AM"
  }
}
```

---

### 1.5 Mark Thread Messages as Read
**Endpoint:** `POST /api/chat/threads/<thread_id>/read/`  
**Auth:** Required  
**Response (HTTP 200 OK):**
```json
{
  "success": true,
  "read_count": 2
}
```

---

### 1.6 Unread Messages Counter (Navbar Badge)
**Endpoint:** `GET /api/chat/unread-count/`  
**Auth:** Required  
**Response (HTTP 200 OK):**
```json
{
  "unread_count": 4
}
```

---

---

### 1.7 Real-Time Delivery (Server-Sent Events & Delta Polling)

#### A. SSE Live Stream
**Endpoint:** `GET /api/chat/threads/<thread_id>/stream/?token=<jwt_token>&since_id=<last_id>`  
**Auth:** Bearer Token header or `?token=` query param (for native browser `EventSource`).  
**Stream Format:**
```http
event: message
data: {"id": 14, "thread_id": "th_123", "sender_role": "OWNER", "text": "...", "is_me": false, "created_at": "..."}

: ping
```

#### B. Delta Polling
**Endpoint:** `GET /api/chat/threads/<thread_id>/poll/?since_id=<last_id>`  
**Auth:** Required  
**Response (HTTP 200 OK):**
```json
{
  "thread_id": "th_123",
  "status": "ACTIVE",
  "since_id": 12,
  "latest_id": 14,
  "new_count": 2,
  "messages": [...]
}
```

---

### 1.8 Moderation: Archiving & Blocking

- **Archive Thread:** `POST /api/chat/threads/<thread_id>/archive/`
- **Unarchive Thread:** `POST /api/chat/threads/<thread_id>/unarchive/`
- **Block Thread:** `POST /api/chat/threads/<thread_id>/block/` (Prevents any further messages from being sent)
- **Unblock Thread:** `POST /api/chat/threads/<thread_id>/unblock/`

---

### 1.9 Real-Time Typing Indicator
- **Broadcast Typing Status:** `POST /api/chat/threads/<thread_id>/typing/`
  - Payload: `{"is_typing": true}` or `{"is_typing": false}`
- **Check Typing Status:** `GET /api/chat/threads/<thread_id>/typing/`
  - Response:
  ```json
  {
    "is_typing": true,
    "typing_user": {
      "user_id": 4,
      "name": "Suresh Owner",
      "role": "OWNER"
    }
  }
  ```
- **SSE Stream Real-Time Push:** The live SSE stream (`/stream/`) automatically emits `event: typing` when the counterpart starts or stops typing.

---

### 1.10 Contact Masking & Privacy (Disintermediation Protection)
- **Default Masking:** Counterpart phone number (e.g., `+91 98*****210`) and email (e.g., `su***@example.com`) are masked by default to prevent disintermediation and protect user privacy.
- **Explicit Contact Sharing:** `POST /api/chat/threads/<thread_id>/share-contact/`
  - Either participant (Buyer or Seller) can click **Share Contact** to unlock and reveal their verified contact number.
  - Automatically posts an in-chat system notification: *"📞 [Name] has shared their verified contact number: [Phone]."*
  - Unmasks phone and email in the counterpart profile.

---

### 1.11 Message Pagination & Infinite Scrolling
- **Endpoint:** `GET /api/chat/threads/<thread_id>/messages/?limit=50&before_id=<oldest_id>` (also supported directly on `GET /api/chat/threads/<thread_id>/`)
- **Query Parameters:**
  - `limit`: Number of messages per page (default: 50, max: 100).
  - `before_id`: Message ID to fetch messages older than this ID (scroll-up history).
- **Response Structure:**
  ```json
  {
    "thread_id": "th_123",
    "count": 50,
    "total_count": 240,
    "has_more": true,
    "oldest_id": 142,
    "latest_id": 192,
    "messages": [...]
  }
  ```

---

### 1.12 Online / Last Seen Presence (Real-time Status Badges)
- **Heartbeat / Ping Endpoint:** `POST /api/chat/presence/ping/` (alias `/api/chat/heartbeat/`)
  - **Auth:** Required
  - **Frequency:** Recommended client-side ping every 30–60 seconds while chat is active or in focus.
  - **Response (HTTP 200 OK):**
    ```json
    {
      "success": true,
      "is_online": true,
      "status_text": "Online",
      "last_seen_at": "2026-10-15T11:37:34Z"
    }
    ```
- **Thread Detail Presence:** `GET /api/chat/threads/<thread_id>/` returns counterpart presence inside `counterpart`:
  ```json
  "counterpart": {
    "id": 4,
    "user_id": "OW0101260001",
    "name": "Suresh Owner",
    "role": "OWNER",
    "presence": {
      "is_online": true,
      "status_text": "Online",
      "last_seen_at": "2026-10-15T11:37:34Z"
    }
  }
  ```
- **Delta Polling Presence:** `GET /api/chat/threads/<thread_id>/poll/?since_id=<id>` returns:
  ```json
  "counterpart_presence": {
    "is_online": true,
    "status_text": "Online",
    "last_seen_at": "2026-10-15T11:37:34Z"
  }
  ```
- **Live SSE Stream Updates:** The SSE stream (`/stream/`) emits `event: presence` whenever the counterpart's presence status changes.
- **Presence Status Formatting:**
  - Online (active within last 2 minutes): `"Online"` (green badge)
  - < 2 minutes ago: `"Active just now"`
  - < 60 minutes ago: `"Last seen Xm ago"` (e.g., `"Last seen 5m ago"`)
  - < 24 hours ago: `"Last seen Xh ago"` (e.g., `"Last seen 2h ago"`)
  - < 7 days ago: `"Last seen Xd ago"` (e.g., `"Last seen 3d ago"`)
  - > 7 days or never: `"Offline"`

---

### 1.13 Quick Reply & Canned Response Chips (Feature 3)
- **Global Quick Replies:** `GET /api/chat/quick-replies/?role=buyer|seller`
- **Thread Contextual Quick Replies:** `GET /api/chat/threads/<thread_id>/quick-replies/`
- **Thread Detail Payload:** `GET /api/chat/threads/<thread_id>/` directly includes `"quick_replies": [...]` so the UI can render 1-tap chip suggestions above the input field instantly.
- **Buyer Suggestions:**
  - *"Is the price negotiable?"*
  - *"Can we schedule a site visit this weekend?"*
  - *"Is this property still available?"*
  - *"Could you please share the floor plan and brochure?"*
  - *"What are the maintenance and parking charges?"*
- **Seller Suggestions (Owner / Builder / Builder Agent):**
  - *"Yes, this property is currently available."*
  - *"Site visits are open Monday to Sunday (10 AM - 6 PM). What time suits you?"*
  - *"The price is slightly negotiable for serious buyers."*
  - *"I will share the brochure and floor plan shortly."*
  - *"The property is located in a prime neighborhood with great connectivity."*

---

### 1.14 Clear & Delete Chat For Me (Feature 5)
- **Clear Chat History:** `POST /api/chat/threads/<thread_id>/clear/`
  - Wipes conversation history **only for the requesting user**.
  - The counterpart's message history is **100% retained and unaffected**.
  - Thread detail for the clearing user shows `messages: []`, `total_messages_count: 0`, and `is_cleared: true`.
- **Delete Conversation from My Chat List:** `POST /api/chat/threads/<thread_id>/delete/` (and alias `DELETE /api/chat/threads/<thread_id>/`)
  - Hides the thread from the requesting user's `/my-chats/` overview.
  - The counterpart still sees the conversation normally in their chat overview.
  - **Auto-Restoration:** If the counterpart sends a new reply or inquiry later, the conversation automatically unhides in the user's `/my-chats/` list and displays only the new message!

---

## 2. Notification & Lifecycle Policies

1. **Authentication Requirement:** Only authenticated users can chat. Unauthenticated requests receive `HTTP 401 Unauthorized`.
2. **Rate Limiting:** Maximum 30 messages per minute per user (`PropertyChatMessageRateThrottle`).
3. **Property Status Lifecycle:** If a property is marked as `sold`, `rented`, or inactive/unapproved, new messages cannot be sent. The API returns `HTTP 400 Bad Request` explaining that the property is closed.
4. **Team Delegation:** Assigned agents on builder project leads (`assigned_agent`) and listing enquiries are automatically granted full permission to view and reply in the property chat thread.
5. **AI Chatbot Bridge:** Leads and inquiries captured via the conversational Smart Assistant automatically create or join the corresponding property chat thread.
6. **Privacy Masking:** Direct phone numbers and emails are masked by default until explicitly shared via `/share-contact/`.
7. **Online Presence:** Real-time presence tracked in high-performance cache without database writes on every ping, with automatic relative time decay ("Online" -> "Active just now" -> "Last seen 5m ago").


