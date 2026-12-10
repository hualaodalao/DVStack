/* 仿真侧平台层：C 测试跑在独立线程里，平台调用把请求投进槽位后阻塞，
   由 SV 侧 dvstack_c_bridge_base 每拍轮询并用用户 hook 完成耗时的总线事务。
   C 永不回调 SV，因此 SV 侧 hook 可以自由消耗仿真时间。 */
#include "dvstack_c_plat.h"

#include <pthread.h>
#include <string.h>

/* SV 侧控制函数（生成的 dvstack_c_ctrl_pkg.sv import）；仿真专用，不进可移植 API */
DVSTACK_C_API void dvstack_c_start(const char* entry);
DVSTACK_C_API int  dvstack_c_poll(unsigned int* addr, unsigned int* data);
DVSTACK_C_API void dvstack_c_done(unsigned int rdata);
DVSTACK_C_API int  dvstack_c_status(void);
DVSTACK_C_API int  dvstack_c_finished(void);
DVSTACK_C_API int  dvstack_c_rc(void);

/* dv build 生成的入口分发表 */
DVSTACK_C_API int dvstack_c_dispatch(const char* name);

static pthread_mutex_t m = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t rsp_cv = PTHREAD_COND_INITIALIZER;

static int req_kind, req_pending, rsp_ready, finished, thread_rc;
static unsigned req_addr, req_data, rsp_data;
static int c_status = -1;
static char entry_name[256];

static unsigned post(int kind, unsigned addr, unsigned data) {
  unsigned out;
  pthread_mutex_lock(&m);
  req_kind = kind;
  req_addr = addr;
  req_data = data;
  req_pending = 1;
  rsp_ready = 0;
  while (!rsp_ready) pthread_cond_wait(&rsp_cv, &m);
  out = rsp_data;
  pthread_mutex_unlock(&m);
  return out;
}

void dv_write32(unsigned int addr, unsigned int data) { (void)post(1, addr, data); }

unsigned int dv_read32(unsigned int addr) { return post(2, addr, 0); }

void dv_status(int status) {
  pthread_mutex_lock(&m);
  c_status = status;
  pthread_mutex_unlock(&m);
}

static void* runner(void* arg) {
  int rc = dvstack_c_dispatch((const char*)arg);
  pthread_mutex_lock(&m);
  thread_rc = rc;
  finished = 1;
  pthread_mutex_unlock(&m);
  return NULL;
}

void dvstack_c_start(const char* entry) {
  pthread_t th;
  strncpy(entry_name, entry, sizeof(entry_name) - 1);
  entry_name[sizeof(entry_name) - 1] = '\0';
  pthread_create(&th, NULL, runner, entry_name);
  pthread_detach(th);
}

int dvstack_c_poll(unsigned int* addr, unsigned int* data) {
  int kind;
  pthread_mutex_lock(&m);
  if (!req_pending) {
    pthread_mutex_unlock(&m);
    return 0;
  }
  kind = req_kind;
  *addr = req_addr;
  *data = req_data;
  req_pending = 0;
  pthread_mutex_unlock(&m);
  return kind;
}

void dvstack_c_done(unsigned int rdata) {
  pthread_mutex_lock(&m);
  rsp_data = rdata;
  rsp_ready = 1;
  pthread_cond_signal(&rsp_cv);
  pthread_mutex_unlock(&m);
}

int dvstack_c_status(void) {
  int s;
  pthread_mutex_lock(&m);
  s = c_status;
  pthread_mutex_unlock(&m);
  return s;
}

int dvstack_c_finished(void) {
  int f;
  pthread_mutex_lock(&m);
  f = finished;
  pthread_mutex_unlock(&m);
  return f;
}

int dvstack_c_rc(void) {
  int rc;
  pthread_mutex_lock(&m);
  rc = thread_rc;
  pthread_mutex_unlock(&m);
  return rc;
}
