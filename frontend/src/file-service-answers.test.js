import {fileOrderAnswerGroups} from './file-service-answers';

test('groups saved customer answers under their service using localized labels', () => {
  const groups = fileOrderAnswerGroups([
    {id: 'item-1', service_id: 'svc-1', name: {en: 'Calibration', el: 'Ρύθμιση'}, fields: [
      {key: 'vehicle', label: {en: 'Vehicle', el: 'Όχημα'}},
      {key: 'consent', label: {en: 'Consent', el: 'Συγκατάθεση'}},
      {key: 'hidden', label: {en: 'Hidden', el: 'Κρυφό'}},
    ]},
    {id: 'item-2', service_id: 'svc-2', name: {en: 'Diagnostics'}, fields: [{key: 'notes', label: 'Notes'}]},
  ], {'svc-1:vehicle': 'Octavia', 'svc-1:consent': false, 'svc-1:hidden': '', 'svc-2:notes': ' Check ECU '},
  value => typeof value === 'object' ? value.el : value, {yes: 'Ναι', no: 'Όχι'});

  expect(groups).toEqual([
    {id: 'item-1', name: 'Ρύθμιση', answers: [
      {key: 'svc-1:vehicle', label: 'Όχημα', value: 'Octavia'},
      {key: 'svc-1:consent', label: 'Συγκατάθεση', value: 'Όχι'},
    ]},
    {id: 'item-2', name: 'Diagnostics', answers: [
      {key: 'svc-2:notes', label: 'Notes', value: ' Check ECU '},
    ]},
  ]);
});

test('ignores missing answers and unsafe non-primitive values', () => {
  expect(fileOrderAnswerGroups([
    {id: 'item', service_id: 'svc', name: {en: 'Service'}, fields: [
      {key: 'missing'}, {key: 'object'}, {key: 'answer'},
    ]},
  ], {'svc:object': {unexpected: 'data'}, 'svc:answer': 0})).toEqual([
    {id: 'item', name: 'Service', answers: [{key: 'svc:answer', label: 'answer', value: '0'}]},
  ]);
});
