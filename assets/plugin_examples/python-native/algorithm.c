/* GPL-3.0-only. Replace this module with a separately licensed implementation
 * only when you hold the necessary rights. No host private API is imported. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
static PyObject* localize(PyObject* self, PyObject* source) {
    if (!PyUnicode_Check(source)) { PyErr_SetString(PyExc_TypeError,"Expected text"); return NULL; }
    return PyUnicode_FromFormat("localized %U",source);
}
static PyMethodDef methods[]={{"localize",localize,METH_O,"Localize one value."},{NULL,NULL,0,NULL}};
static struct PyModuleDef module={PyModuleDef_HEAD_INIT,"algorithm",NULL,-1,methods};
PyMODINIT_FUNC PyInit_algorithm(void) { return PyModule_Create(&module); }
